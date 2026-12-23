# Phase 2 operator and evaluation guide

## Run the offline stack

Use a fresh Compose project for each demo. The existing development environment can be extended by rerunning local_env.py. It adds missing random manager tokens without rotating the Phase 1 identities. PowerShell from the repository root:

```powershell
python scripts/local_env.py
$env:COMPOSE_PROJECT_NAME='bridge-rag-trial'
$env:API_PORT='18004'
$env:DB_NAME='bridge_test'
$env:INVESTIGATION_MODE='rag'
docker compose build api
docker compose up --wait db
docker compose run --rm init
docker compose run --rm --no-deps test pytest -q
docker compose run --rm --no-deps test python scripts/evaluate.py
docker compose up -d api worker
python scripts/rag_demo.py
docker compose restart db api worker
python scripts/rag_demo.py --verify
```

Run tests only on a disposable database with the polling worker stopped. The tests truncate synthetic rows. The default simulation mode preserves Phase 1. Switch modes only after draining pending work because the worker selects the handler at execution time. Downgrade to 0002 drops Phase 2 data and converts managers to readers. Re-upgrade and seed to restore development roles. Back up data before downgrading.

## API and authority

Send a bearer credential for a manager to POST /v1/documents with JSON fields name, service, kind (runbook or log), acl (tenant or manager) and content. Use synthetic plain text or Markdown under a safe .txt or .md basename. The decoded content limit is 32 KiB. The API normalizes line endings, treats markup as text and hashes the normalized body. CHUNK_SIZE and CHUNK_OVERLAP default to 600 and 60 Unicode characters. Chunk IDs derive from document UUID, version and starting offset. Rebuild the revision if switching models. Duplicate submissions reuse the current receipt.

The bounded local ingestion job runs inline. HTTP 201 returns document, version, ingestion, digest, model and status. GET /v1/ingestions/{id} is manager-only. Embedding failures roll back the new revision and return 503 with the failed job location. GET /v1/documents/{id} resolves current metadata. DELETE retires the active revision. Old revisions remain stored. A single transaction publishes the complete version. Concurrent updates serialize on the document row.

Submit incidents using the Phase 1 contract. GET /v1/incidents/{id}/findings returns the structured result. Resolve each citation with GET /v1/evidence/{id}. Offsets are half-open character ranges in normalized text. Retiring or superseding a cited revision hides the associated finding. The queue never reads manager-only material. Log uploads require timezone-aware observed_at. An optional linked_incident must match tenant and service. Explicit links override time only for that incident. Unlinked events use the inclusive 30-minute window on either side of incident time defined by bridge.log_window(). Change it through a reviewed migration. Retrieval and worker RLS use the same function. The worker environment no longer configures access. Legacy undated logs are excluded. Use sanitized synthetic input. Pattern filters catch common sensitive strings and instructions but cannot certify arbitrary input as clean.

```mermaid
flowchart LR
 Manager --> Validate --> Chunk --> Embed --> Publish
 Publish --> DB[(PostgreSQL)]
 API --> Intake --> DB
 DB --> Lease --> Context --> Retrieval
 Retrieval --> Extract --> ValidateAnswer --> FencedCommit --> DB
```

```mermaid
sequenceDiagram
 participant W as Worker
 participant D as PostgreSQL
 participant G as Local extractor
 W->>D: Renew lease and bind owner, job and epoch
 D-->>W: Scoped incident and authorized current passages
 W->>G: Bounded corroborated runbook and log evidence
 G-->>W: Structured answer or abstention
 W->>D: Recheck lease and lock job
 W->>D: Commit finding, citation links and completion together
```

## Retrieval and generation choices

GIN indexes English full-text search. The lexical branch uses websearch syntax and cover density. The semantic branch uses cosine distance on 384-dimensional vectors with a 0.25 similarity floor and an HNSW index. Query plans may choose exact scans for small filtered sets. Branches apply RLS, active revision, service, kind, tenant-visible ACL and embedding revision constraints before limiting to three times K. Reciprocal rank fusion sums 1/(60+rank) by chunk ID with UUID tie breaks. This avoids fitting a joint score scale. Learned reranking is deferred because there is no measured incremental gain.

The fixture hashes terms into 384 bins. The optional CPU encoder uses Apache-2.0 sentence-transformers/all-MiniLM-L6-v2, pinned to 1110a243fdf4706b3f48f1d95db1a4f5529b4d41. It trades long context for a small CPU footprint. Allow about 23 MB for AVX2 quantized ONNX weights plus tokenizer, native runtime, Python packages and inference memory. Both asset hashes are checked at load. Inputs truncate at 256 tokens, use masked mean pooling and L2 normalization in batches of 16. Log timing and batch size only. Provider calls have a five-second caller deadline and at most two attempts. Running native calls may finish after cancellation. The two-thread executor limits concurrent computation.

Use CPython 3.12 on an AVX2 machine and a disposable local database. For the host evaluation, expose only loopback using this local ignored override in .tools/eval.yaml:

```yaml
services:
  db:
    ports: ["127.0.0.1:55439:5432"]
```

```powershell
$env:COMPOSE_FILE='compose.yaml;.tools/eval.yaml'
docker compose up -d --wait db
uv sync --frozen --extra local
uv run --frozen --extra local python scripts/model.py
$env:APP_ENV='test'
foreach ($line in Get-Content .env) {
    if ($line -match '^(TOKEN_[AB]_MANAGER|API_PASSWORD)=(.+)$') {
        [Environment]::SetEnvironmentVariable($Matches[1],$Matches[2],'Process')
    }
}
$env:API_URL='postgresql+psycopg://db_api:'+$env:API_PASSWORD+'@127.0.0.1:55439/bridge_test'
uv run --frozen --extra local python scripts/evaluate.py
$env:MINILM_DIR='.tools/minilm'
uv run --frozen --extra local python scripts/evaluate.py
```

Run from the same initialized project as above. Set MINILM_DIR consistently on both native API and worker for local model operation. Compose defaults to fixtures. The extractor emits only allowed deterministic fields and verbatim possible-cause passages. Its token counts use a local word/punctuation tokenizer and cost is zero. The strict validator requires the extractive template. The optional native worker setting GENERATION_PROVIDER=llama-local selects the loopback adapter. The [portfolio approval](phase2-review.md) covers hosted synthetic evaluation with Qwen2.5-1.5B-Instruct. Independent human validation remains deferred. There is no tool executor.

## Evaluation custody and interpretation

The version-one synthetic JSON manifests contain 40 development and 80 sealed held-out cases with 20 held-out missing cases. The first eight development scenarios are tagged. Rejection and ambiguous receipt tags describe downstream situations only. The evaluator checks hashes, split sizes and family separation, uses temporary transaction-scoped data and scores only development cases. Two labeled spans per answerable query cap achievable precision at 0.40 for K=5. Ranking relevance uses binary span labels and reciprocal rank. Human grading remains pending. Manifest hashes are in scripts/evaluate.py. Keep sealed labels out of tuning. Local hash checks detect changes but repository access does not enforce independent custody.

On the 29 answerable cases, real MiniLM semantic and hybrid both reached recall 1.0, precision 0.40 and MRR 1.0. Lexical reached 0.5172, 0.2069 and 0.6897. Eight of eleven missing queries yielded MiniLM candidates. Development tuning therefore required two shared terms before citing a hit. On this same development split, extractive runbook-only checks went from 58/147 matched citations to 58/58 and 3/11 to 11/11 abstentions. These are model-selection observations on templated queries. The workflow additionally requires matching log evidence. Independent grounding, 0–2 reviewer relevance and held-out generalization remain unmeasured. Preserve the thresholds in [the evaluation protocol](evaluation-strategy.md).

## Generation and evidence policy v3

The worker passes a bounded service, description, severity, event time and eligible quotes to the generator. It excludes suspicious inputs, requires corroborating log and runbook candidates, and labels passages as untrusted. A two-term match is a retrieval filter only. The model sees aliases scoped to this request. Prompt data over 1350 bytes fails closed. With no eligible evidence the worker records an abstention without invoking the LLM.

The model selects whole quotes and a read-only step under constrained decoding. Empty selections abstain even with candidates. A nonempty result requires a log observation. Only runbook quotes explicitly marked as possible causes can be hypotheses. The server rejects duplicate, unknown or mismatched aliases, reconstructs claims from exact quotes and rechecks cited chunks under the renewed lease. Candidate retrieval does not itself create a citation. This is extractive selection, with no free-form factual synthesis. Exact quotation establishes provenance only. A model can select an irrelevant or contradictory passage.

See [hosted trials and limitations](phase2-review.md).

### Consistency and sufficiency

Before generation the worker evaluates the entire eligible candidate set, including passages the model might omit. A bounded English grammar compares normalized event subjects, observation polarity and possible causes. A runbook is never an observation. Explicit negation, uncertainty, contrast, competing explanations, mismatched subjects and unrecognized observation forms lead to review. Direct incident links, ACLs and the migration-controlled time window are unchanged. The existing evidence-selection-v2 prompt still operates only on admitted inputs.

Two failed semantic validations produce a review-required finding via the ordinary fenced transaction. Malformed generated JSON, invalid claim references and invalid hypotheses are content failures. Missing provider envelopes, HTTP errors, wrong models, deadlines, budget errors and mixed infrastructure/content failures remain operational errors. A lost lease or revoked selected chunk still prevents publication. Request state propagates into the validation executor, sharing usage only between attempts of one investigation. No schema change is required because finding metadata lives in JSONB. No external action or human review workflow is invoked.

This policy deliberately accepts a narrow class of short, structured English incident statements. It cannot infer intent, temporal order or causality in arbitrary prose. Negation scope can be ambiguous. Complex valid reports can trigger unnecessary review. A misleading runbook can still present an incorrect but syntactically compatible cause. Retrieval misses and the top-three limit per source can hide contradictory evidence. Rejected, private and unrelated material is never sent for external adjudication.
