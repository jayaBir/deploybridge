# Architecture

## System context

```mermaid
flowchart LR
 Alert[Customer alert relay] --> Platform[DeployBridge]
 Docs[Runbooks and logs] --> Platform
 Lead[On-call reviewer] <--> Platform
 Platform <--> Model[Approved model endpoint]
 Platform --> Ticket[Customer ticket system]
```

## Modules and communication

```mermaid
flowchart TD
 UI[Incident queue and config UI] --> API[API and authentication]
 API --> Tenant[Tenant policy]
 API --> Incident[Incident service]
 API --> Approval[Approval service]
 Incident --> DB[(PostgreSQL and job queue)]
 Approval --> DB
 Worker[Workflow worker] <--> DB
 Worker --> Retrieval[Evidence retrieval]
 Worker --> LLM[Structured model adapter]
 Worker --> Adapter[Connector dispatcher]
 Ingest[Ingestion worker] --> Retrieval
 Retrieval --> DB
 Worker --> Audit[Audit ledger]
 Audit --> Archive[Retention-locked archive]
 Worker --> Telemetry[Metrics and traces]
 Eval[Offline evaluation] --> Worker
```

One codebase and release artifact. API modules call domain services in-process. The API commits domain state and jobs atomically. Workers lease jobs with expiry and checkpoint each transition. Ingestion owns parsing, provenance and publication. Retrieval owns lexical/vector ranking and access filters. The model adapter accepts redacted context and returns schema-validated proposals. Only the dispatcher holds scoped write credentials. Approval owns policy checks independently of model output. Evaluation runs isolated fixtures with a recording adapter.

## Investigation lifecycle

```mermaid
sequenceDiagram
 participant C as Alert relay
 participant A as API
 participant D as Database
 participant W as Worker
 participant H as Reviewer
 participant T as Ticket connector
 C->>A: Signed event
 A->>D: Tenant-scoped incident and job transaction
 A-->>C: 202 with incident reference
 W->>D: Lease and load evidence
 W->>W: Retrieve, analyze, validate citations
 W->>D: Save summary and versioned proposal
 H->>A: Approve exact proposal
 A->>D: Record decision and enqueue when quorum reached
 W->>D: Recheck policy, version and expiry
 W->>T: Submit authorized mutation
 T-->>W: External receipt
 W->>D: Store receipt, audit event and terminal state
```

## Evidence lifecycle

```mermaid
flowchart LR
 Upload --> Quarantine --> Parse --> Redact --> Chunk
 Chunk --> Embed --> Stage --> Publish
 Query --> Filter[Tenant and ACL filters]
 Filter --> Lexical
 Filter --> Vector
 Lexical --> Fuse
 Vector --> Fuse
 Publish --> Vector
 Publish --> Lexical
 Fuse --> Cite[Revision and span citations]
```

Chunk by heading and token budget with overlap at long sections. Preserve stable document revision, paragraph offsets, source ACL and service tags. Publish a revision only after all chunks and embeddings succeed. Pin embedding version per index. Fuse lexical and vector ranks using reciprocal rank fusion, then pass bounded results to the model. Resolve every cited span under the reader's current permissions.

## Execution and approval

The implemented [A1 graph](phase3.md) follows this lifecycle. The wider architecture describes future integration and deployment work.

```mermaid
flowchart TD
  Claim[Leased job] --> Collect[Scoped incident context]
  Collect --> Evidence[Read authorized logs and runbooks]
  Evidence --> Generate[Phase 2 investigation]
  Generate --> Validate[Validate claims and citations]
  Validate --> Needs[Needs evidence]
  Validate --> Manual[Manual review]
  Validate --> Propose[Prepare internal comment]
  Propose --> Pause[LangGraph interrupt and PostgreSQL checkpoint]
  Pause --> Decision[Lead decision or expiry]
  Decision --> Resume[Resume from locked domain state]
  Resume --> Closed[Rejected or expired]
  Resume --> Dispatch[Recheck current authority]
  Dispatch --> Blocked[Blocked]
  Dispatch --> Recorded[Unique local comment and uncertain operation]
  Recorded --> Reconcile[Reconcile by operation ID]
  Reconcile --> Receipt[Receipt and completion]
  Reconcile --> Manual
```

Provider outage triggers bounded backoff within budget, then manual triage. Invalid model output permits one constrained regeneration, then manual review. Expired inbound credentials fail authentication. Expired outbound OAuth credentials permit one renewal, then suspend and alert the admin. Duplicate ingress returns the original incident. Denied reads disclose no foreign evidence. Rejected or expired proposals cannot dispatch. Edits require fresh approvals. Resume interrupted work from the last durable transition. For external timeouts reconcile using a provider idempotency key or a searchable operation marker. If neither proves the outcome, hold for human reconciliation. Apply capped jittered retries to safe transient calls, respect Retry-After and enforce tenant concurrency and timeout budgets.

## Onboarding

```mermaid
flowchart LR
 Discover --> Region --> Identity --> Secrets[Register secret references]
 Secrets --> Map[Map sources and action policy] --> DryRun[Read-only fixture replay]
 DryRun --> Review[Owner and security sign-off] --> Enable
```

Version configuration and validate changes before activation. Store credential references separately. Pin runs to a config version and apply current revocations at read and dispatch time. Admin UI previews mappings and approval requirements.

## Deployment

```mermaid
flowchart TD
 Browser --> TLS[Regional HTTPS ingress]
 TLS --> API[Private API task]
 API --> PG[(Private PostgreSQL with pgvector)]
 Worker[Private worker task] --> PG
 Worker --> S3[Regional object storage]
 Worker --> Egress[Allowlisted provider and connector egress]
 Worker --> SM[Secrets Manager]
 API --> Obs[Redacted telemetry]
 Worker --> Obs
```

Compose provides local API, worker and PostgreSQL. Proposed AWS topology uses ECS Fargate, RDS and S3 with separate task roles, encrypted backups and private database access. Separate dispatcher identity from read-only analysis workers. Use a separate regional stack for B. Scale workers by queue age, bound per-tenant concurrency and connection pools, then profile SQL/vector selectivity before partitioning. Observe API rate/errors/duration, queue age, step spans, model tokens and connector outcomes. Tie traces to pseudonymous run IDs. Emit outcome counters after durable transitions.

## Durable processing contract

Use PostgreSQL jobs in the incident database. Commit delivery, incident, run and initial ready job together; a rollback exposes none of them. A short claim transaction selects eligible rows by next eligible time and ID using FOR UPDATE SKIP LOCKED, sets leased, increments attempt and epoch, records owner and deadline, then commits. Perform network work outside that transaction. Proposed lease is 60 seconds with renewal every 20 seconds. Every completion and renewal compares owner, epoch and unexpired deadline. Expired owners cannot commit results.

Allowed job transitions are ready or due retry_wait to leased; leased to succeeded, retry_wait or failed. On lease expiry the reaper fences the old owner and schedules retry_wait or failed. For an uncertain dispatch it schedules reconciliation instead of resending. Waiting for evidence or approval is durable domain state with no leased job. A valid new decision or evidence event enqueues the next step. Use at most five job attempts with jittered exponential delay starting at two seconds, capped at five minutes; respect longer provider Retry-After or suspend when the deadline expires. Permanent errors fail immediately. Keep sanitized cause and attempt history, alert the duty queue and expose failed status.

Under the same database transaction as a successful step, advance the domain version, store the corresponding graph checkpoint and enqueue the next job. Require an adapter that participates in that transaction or reconstruct graph state from committed domain transitions; reject independent checkpoint commits as a source of authority. Domain state owns approvals and operations. A restart loads the last committed version and ignores stale completions. Authorized operators may reprocess a failed read/analysis step with a reason and a new generation linked to its predecessor. Reprocessing never clears an uncertain operation or reuses approval for a changed proposal.

## Phase 4 external dispatch

The local graph still constructs the validated checkout text. PostgreSQL selects local recording or a schema-2 sandbox proposal from the administrator mapping. The graph resumes the approved decision under lock. For JSM it commits an uncertain outbox and remote intent without writing any local comment. The dispatcher claims only its permitted tenant and operation. After a read-only request check, a fresh transaction checks the current authority and fences the POST. HTTPS happens after commit. Reconciliation uses paginated reads plus direct ID verification before a separate fenced receipt transaction. See the [operating procedure](phase4.md).

## Phase 5 regional B1 implementation

[Regional runbook](phase5.md) covers the isolated Compose profile. The authenticated API calls a fixed set of B1 routines. Configuration preview and intake share the same deterministic playbook route. Each accepted row enters the duty queue immediately. A gateway fault with a healthy carrier can advance from pending to ready with supervisor and security decisions in either order. Conflicts stay on hold. A negative decision cancels pending or ready work. A tenant installation lock orders imports, enrollment, decisions and simulation. Permission checks lock membership, roster and evidence until commit. This coarse serialization suits the small offline workload.

The worker uses the login-bound regional work list, purges expired evidence and processes ready or uncertain cases. Successful local renewal extends simulated validity by five minutes. An unauthorized or failed renewal suspends the case in manual review. The simulated ledger and workflow transition share one database transaction. Uncertain outcomes permit lookup only. A real network connector would need a separate pre-send fence and reconciliation protocol like A1. No external I/O occurs in this transaction.

## Phase 6 private smoke topology

The [proposed profiles](phase6.md) implement the private subset of the target architecture. Both profiles isolate state, VPC, credentials, storage and runtime. Only the task itself can reach the loopback API. The shared worker uses simulation. The regional maintenance worker only purges expired evidence. A digest-preserving operator copy into private ECR avoids general internet access from tasks. Ingress, external providers and archive writes remain disabled. The [runbook](phase6-runbook.md) separates CI, package delivery, infrastructure bootstrap, schema migration and service activation.
