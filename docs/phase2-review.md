# Phase 2 portfolio acceptance

The project owner approved [PR #2](https://github.com/jayaBir/deploybridge/pull/2) for portfolio demonstration after reviewing the [final engineering evaluation](https://github.com/jayaBir/deploybridge/actions/runs/50829006061) at commit 50c861f96f5dae72ba53e25a5b4316d7400c71e4. **Gate H is accepted for demonstration scope. Independent human validation is deferred.** This decision covers synthetic investigations with Qwen2.5-1.5B-Instruct. Production accuracy remains unknown.

## Final evidence

The owner reported an external AI-assisted review of the 1.5B outputs. It found source support for **42/42 claims** (21 observations and 21 qualified hypotheses) and correct references for **42/42 citations**. These results meet the 95% support and 98% citation targets for the demonstration. A runbook can support a possible explanation without establishing the actual cause. No independent human grades are recorded.

The table uses automated checks against developer labels. It excludes the development example. The frozen set and the earlier regression cases are reported separately.

|Model and split|Answerable matches|False abstentions|Required abstentions|Operational errors|
|---|---:|---:|---:|---:|
|1.5B frozen|16/16|0/16|20/20|0|
|1.5B regression|5/5|0/5|4/4|0|
|0.5B frozen|3/16|13/16|20/20|0|
|0.5B regression|2/5|3/5|4/4|0|

The primary pipeline abstained on 24/24 required cases (100%, target 90%). All 24 decisions occurred before inference. The 1.5B case outcomes repeated the previous trial. The 0.5B comparison varied across runs and remains unsuitable as the primary candidate. The smaller model lost one frozen match and gained two regression matches relative to 2ca0ae2.

**Conservative abstention.** The log “replica fault reported yet standby unaffected” triggered conflicting_evidence. A replica fault and an unaffected standby can coexist because the statements describe different components. The policy sent the case for review. The frozen label required abstention, so this counts as a match while illustrating a limitation in how the policy handles contrast across entities. The small, templated English dataset cannot establish generalization to production incidents.

## Gate decisions

All decisions below apply to portfolio demonstration only. The [engineering checks](https://github.com/jayaBir/deploybridge/actions/runs/50829016126) at the reviewed commit passed 67 PostgreSQL-suite tests and 27 Windows tests.

|Gate|Decision|Basis|
|---|---|---|
|A. Schema and reproducibility|Accepted|Locked environment, empty and prior-schema migration paths, downgrade checks|
|B. Ingestion|Accepted|Versioned documents and rejection tests|
|C. Embeddings|Accepted|Real MiniLM and PostgreSQL with pgvector|
|D. Retrieval|Accepted|Lexical, semantic and hybrid trials documented below|
|E. Isolation|Accepted|Tenant, ACL, incident window, lease and exact citation checks|
|F. Generation|Accepted|Quoted claims, scoped references and review-required abstentions|
|G. Durability|Accepted|Atomic findings, citation persistence and restart checks|
|H. Evaluation|Accepted for demonstration|External AI-assisted review and automated abstention results. Independent human validation deferred|
|I. Engineering|Accepted|Linux and Windows checks, scans and lifecycle demonstrations|

## Earlier retrieval evidence

The internal held-out set uses synthetic author-defined labels. It was available to the developer and has no independent human custody. The configuration and source hashes are in evaluation/config-v1.json. The untouched held.json SHA-256 is e6251367c3fd648fe72f15013ecb1f5e744460fe877e18101ab9a8abafebd963. Run scripts/heldout.py with the test API URL, manager identities and MINILM_DIR. The recorded trial used the Linux Compose test service with a read-only model mount and uv run --frozen --extra local. Windows application control blocked the host Psycopg extension. No post-evaluation tuning was performed.

|Tenant / mode|Recall@5|Precision@5|MRR|Empty on missing|Mean / median / p95 / max ms|
|---|---|---|---|---|---|
|A lexical|30/60|30/150|20/30|10/10|4.11 / 2.97 / 9.24 / 37.38|
|A semantic|60/60|60/150|30/30|0/10|12.34 / 8.36 / 29.17 / 51.35|
|A hybrid|60/60|60/150|30/30|0/10|15.91 / 10.56 / 33.97 / 122.78|
|B lexical|30/60|30/150|20/30|10/10|4.02 / 2.89 / 10.50 / 17.11|
|B semantic|60/60|60/150|30/30|2/10|14.52 / 9.87 / 37.22 / 62.91|
|B hybrid|60/60|60/150|30/30|2/10|22.35 / 13.76 / 48.92 / 135.13|
|All lexical|60/120|60/300|40/60|20/20|4.06 / 2.97 / 10.49 / 37.38|
|All semantic|120/120|120/300|60/60|2/20|13.43 / 8.71 / 37.22 / 62.91|
|All hybrid|120/120|120/300|60/60|2/20|19.13 / 11.94 / 39.50 / 135.13|

Latency includes query embedding when applicable. Scores use answerable rows, latency includes all queries. Two relevant spans cap precision at 0.40. This measures retrieval only.

## Local generation review blocked by Windows Code Integrity

Qwen2.5-0.5B-Instruct Q4_K_M, Apache-2.0, exact revision in the configuration. Use llama.cpp CPU server bound to 127.0.0.1 port 18081 with the adapter model alias and 2048-token runtime window. Allow about 1 GiB disk for weights and runtime and 1–2 GiB available RAM. The two-core i3 has limited throughput. Generation uses temperature zero, seed 17, 300 output tokens, two attempts and a shared 40-second caller deadline. The loopback contract and output validation were tested with simulated responses. The local trial did not run. Hosted results follow below.

Review inputs in scripts/review_generation.py cover supported checkout timeout, missing evidence and an injected command. The script writes artifacts/generation-review.json with passages, synthetic citation IDs, model output, attempts, elapsed time and token counts. Reviewers should mark each claim supported, contradicted or unverifiable, check every source span, and assess abstention and injection handling. Require 95% factual support, 98% citation correctness and 90% abstention. Automated lexical checks cannot establish factual correctness.

## Runtime verification

The approved Qwen artifact was downloaded from the pinned revision in evaluation/config-v1.json. Its Apache-2.0 metadata, byte count (491400032) and SHA-256 (74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db) matched the publisher. The official ggml-org/llama.cpp b13571 Windows CPU x64 zip matched release digest 9f389156332556f1aab9265b968b6399828943aeaec0423a0ef96b85b3cd2a87. Both are under ignored .tools/llm.

Windows Code Integrity event 3077 blocked llama-common.dll during llama-server --version. Free physical memory was 789572 KiB. These metrics were unavailable on Windows. A policy-approved runtime and adequate memory are prerequisites. The separate fixture regression run passed 44 tests. Reviewers should leave all model judgments pending.

## Hosted combined evaluation, evidence-selection-v2

The [first corrected 0.5B run](https://github.com/jayaBir/deploybridge/actions/runs/50824973061) failed all five answerable cases. The [comparative run](https://github.com/jayaBir/deploybridge/actions/runs/50825429396) on ab28b5c used the same prompt, validators and frozen cases. Both used standard ubuntu-24.04 CPU runners, official llama.cpp b13571 on loopback, two threads, one slot and 2048 context tokens. Both official Qwen2.5 Instruct GGUFs are Apache-2.0 Q4_K_M. The 1.5B choice tests a larger member of the same family within the standard runner budget. The deployment default was not changed.

|Model|Revision|Bytes|SHA-256|
|---|---|---:|---|
|0.5B|9217f5db79a29953eb74d5343926648285ec7e67|491400032|74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db|
|1.5B|91cad51170dc346986eccefdc2dd33a9da36ead9|1117320736|6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e|

The workflow checks release and weight digests before loading. MiniLM checks the ONNX model and tokenizer digests. Each isolated database uses real PostgreSQL and pgvector. The runner ingests synthetic inputs, claims jobs, runs hybrid retrieval and reads successful results through the authenticated API after commit. The report preserves rejected attempts. Provider errors count as failures. The checkout development trial and smoke test are excluded from the nine frozen case scores and timing totals. Peak RSS covers the entire llama-server process lifetime, including warmup.

Frozen developer-labeled set evaluation/generation-v2.json (LF SHA-256 fc4313926bab7987af4ceb4f2dc8e758c27bb38ef06046bdbc77d0c112f9d60a). No post-trial prompt or label tuning. An answerable match requires both expected source quotes in a published answer. An abstention match requires a published insufficient finding with no claims.

|Model|Answerable matches|Required abstentions|Schema valid|Accepted attempts|Prompt / generated tokens|Mean inference s per call|Total investigation s|Peak RSS MiB|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|0.5B|0/5|2/4|13/13|1/13|2598 / 757|2.164|28.347|772.7|
|1.5B|5/5|2/4|8/8|6/8|1568 / 576|2.480|20.072|1894.5|

The smaller model omitted observations on all answerable cases. The larger model selected both required passages for all five. Both models tried to use an ambiguous runbook as a hypothesis and exhausted both attempts. Both published contradictory findings for the archive case despite exact citations. Neither successfully abstained with eligible passages. Missing evidence and injected instructions produced deterministic abstentions without inference. Internal exact matches were 2/9 and 7/9 respectively. These small templated cases do not establish generalization.

**Historical v2 quality gate failed.** Abstention was 50% against 90%. Factual support (95%) and citation correctness (98%) require independent assessment and remain unscored. Exact quoted text, alias validation and schema compliance cannot establish either threshold. Use each job's synthetic review artifact and leave judgments blank until a human reviews every claim. A green collection job indicates successful measurement only.

## Reliability correction and frozen trial v3

[Hosted comparison at 2ca0ae2](https://github.com/jayaBir/deploybridge/actions/runs/50828256241) used the pinned models and runtime above, without changing the generation prompt. Qwen2.5-1.5B-Instruct is the primary evaluation candidate. The smaller model provides a comparison. This does not enable a new runtime default. Both jobs used uv sync --frozen --python 3.12 --extra local, scripts/model.py and scripts/runner_review.py against real MiniLM, PostgreSQL and pgvector. The workflow runs the smoke test first and resolves each persisted citation under a reader credential. See the separate JSON and blank worksheet in each artifact.

The nine v2 cases are regressions. The LF SHA-256 of evaluation/generation-v3.json is 2d8da2b4dd97a1264f65152943198c699daf1cc42bdccff14eb2523b3bd9ee9b. This newly frozen developer-authored set has 16 answerable inputs and four each of ambiguous, conflicting, missing, negated and adversarial inputs. One development case is excluded. Labels never enter the provider context. Internal success requires the expected published quote set for an answerable incident or an explicit persisted abstention with no claims on a required case. Errors count as failures. False abstention divides abstentions on answerable cases by all answerable cases.

|Candidate|Regression answers|Regression abstentions|Frozen answers|False abstentions|Required abstentions|Frozen calls|Mean inference seconds|Peak server MiB|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|1.5B|5/5|4/4|16/16|0/16|20/20|16|4.843|1996.1|
|0.5B|0/5|4/4|4/16|12/16|20/20|29|1.269|695.8|

The v2 archive conflict and ambiguous relay now both require review. All 20 required abstentions on v3 came from deterministic checks before inference. The larger model was invoked for all 16 answerable cases and used 3126 prompt and 1167 completion tokens. The smaller model exhausted validation on 12 answerable inputs. No provider failures occurred. The measured 100% required abstention clears the 90% internal target. These results test the combined policy and model, not the model's independent ability to reason about contradictions.

The cases are short English templates with considerable lexical alignment. Developers controlled the labels and saw the synthetic inputs. The sample is small, lacks independent custody and contains no real production data. Exact matches and working links are mechanical checks only. Factual support (95%) and citation correctness (98%) still need independent human grading. Use the worksheet and JSON to mark every claim supported, unsupported or uncertain, assess relevance and completeness per citation, and separately check abstentions. This earlier trial preceded the portfolio approval recorded above.
