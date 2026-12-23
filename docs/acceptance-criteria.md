# Acceptance gates

The owner accepted [Phase 2 gates A through I](phase2-review.md) for portfolio demonstration only. Gate H uses an external AI-assisted review. Independent human validation is deferred. The broader release criteria below remain unchanged.

|Gate|Evidence required for approval|
|---|---|
|Phase 0 design|Reviewer can trace A1 and B1 through contracts, state, data ownership, dispatch authorization and proposed metrics. Verify seven diagrams, remote configuration, exclusions and working tree. Record open assumptions and approval decision.|
|R1 ingress|Concurrent duplicate requests produce one incident/job; changed payload conflicts; invalid signatures and replay outside window fail.|
|R2–R3 evidence|Document version switch is atomic; foreign or revoked evidence is unavailable. Held-out retrieval, citation and abstention gates in evaluation protocol pass.|
|R4 dispatch|Denied, rejected, expired, stale or incomplete decisions produce zero external writes. Multiple workers cannot enqueue two dispatches. Uncertain writes reconcile or stop.|
|R5–R6 customer fit|A1 produces one approved comment. B1 enforces two distinct reviewers, credential renewal and region restriction. Authorized staff can trace each citation and receipt.|
|R7 operations|Reproduce quality and latency reports, review cost and restore evidence, verify archive anchor and deletion replay. Report failures explicitly.|

Phase 0 review covers design and repository setup only. Later gates require executed evidence. The owner must resolve or explicitly defer discovery assumptions, approve architecture and separately authorize implementation.

## Foundational negative cases for later execution

Run on real PostgreSQL under actual runtime roles. Try missing tenant context, forged tenant selector, foreign composite reference, reused pooled session after rollback, foreign source in a worker payload and foreign nearest-neighbor chunks. Require denied writes, no foreign IDs or excerpts and no cross-tenant joins. In B, link two login identities to one person and attempt both approvals. Reject self-approval under configured separation, withdrawn roles and expired decisions.

Race two deliveries and two workers; kill a lease holder before and after checkpoint commit. Require one incident, one initial job and rejection of the stale epoch. Race two dispatchers, drop the external response and restart. Require one local operation, reconciliation before resend and a manual state if proof is unavailable. Exercise retry exhaustion, reasoned operator replay and region-denied model routes. Exhaust token and tenant funding reservations concurrently; observe zero calls after denial. Use the [evaluation protocol](evaluation-strategy.md) to report each evidence class separately.

## Phase 3 local acceptance

The owner granted final independent engineering approval for implementation `3ef0190c6d6ffeb0a13bb480182c8b16cf4a0eff` on [PR #3](https://github.com/jayaBir/deploybridge/pull/3). All decisions below apply only to the local Meadowline A1 demonstration.

|Gate|Decision|Verified behavior|
|---|---|---|
|A · LangGraph|Accepted|The investigation pauses for review and resumes from a recorded decision.|
|B · Durable checkpoints|Accepted|PostgreSQL preserves the interrupt and proposal digest across restarts.|
|C · Read-only tools|Accepted|Tool access stays within the authorized incident and tenant.|
|D · Evidence routing|Accepted|Missing support prevents a comment. Generation uses deterministic fixtures.|
|E · Human decision controls|Accepted|A scripted duty lead can reject after evidence revocation. Approval requires current access and the exact proposal.|
|F · Proposal and recording integrity|Accepted|The body matches the committed finding and citations. Reconciliation verifies a single local receipt.|
|G · Database isolation|Accepted|Runtime roles enforce tenant boundaries, evidence access and lease fencing.|
|H · Failure isolation|Accepted|Invalid checkpoints enter manual review. Unrelated workflows continue and uncertain operations retain their identity.|
|I · Regression and security|Accepted|[Linux and Windows CI](https://github.com/jayaBir/deploybridge/actions/runs/51330493708) passed on the approved implementation.|

### Reproduction checks

|Boundary|Reproducible check|
|---|---|
|Real orchestration and interruption|A1 Compose lifecycle, native checkpoint reload and decision resume|
|Isolation and authorization|PostgreSQL graph tests for foreign tenants, checkpoint access, wrong roles, changed action and self-approval|
|Versioning and revocation|Reapproval after revision, expiry before and after decision, evidence and membership revocation|
|Durability and idempotency|Duplicate delivery and decision replay, competing workers, stale epoch, rollback, uncertain reconciliation and receipt uniqueness|
|No premature mutation|Missing evidence, rejection, expired and revoked cases leave zero comments|
|Regression baseline|Windows, PostgreSQL, migration, wheel, lint, typing, Gitleaks, pip-audit and restart jobs|

See the [operator guide](phase3.md) for recovery procedures. The scripted duty lead is a test identity. A live Jira or ServiceNow write is outside Phase 3.

## Phase 4 integration gate

Review [sandbox readiness](phase4.md) separately from engineering CI. Require authenticated concurrent ingress, destination and approval binding, scoped credentials, denial tests, fenced claims, rate limits, lost-response recovery, single internal POST and verified read-back in controlled HTTP and PostgreSQL. Retain all prior regression gates. Genuine acceptance remains open pending authorized personal Free site evidence, explicit owner permission for one exact action and independent remote verification including customer invisibility. Simulated receipts cannot satisfy this gate.
