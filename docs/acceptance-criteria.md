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

## Phase 4 single-operator acceptance

The owner accepted all nine gates for the Meadowline A1 single-operator portfolio demonstration on implementation `6947a1fe8b9868152f7e323825bc80dfddbe6ad4`. See the [sanitized evidence](phase4-evidence.md) and [operator guide](phase4.md).

|Gate|Decision|Basis|
|---|---|---|
|A · Connector architecture|Accepted|Typed JSM connector, fixed destination, internal visibility, receipt lookup and separate offline adapter.|
|B · Signed ingress|Accepted|Two signed deliveries produced one incident and one job. Offline tests cover concurrent replay and denial paths.|
|C · Credentials|Accepted|The actual write credential passed active account and request checks. Dispatch pinned the verified credential. The owner later revoked it.|
|D · Authorization|Accepted|The owner manually approved the exact version and digest through the distinct duty-lead principal before expiry.|
|E · Dispatch reliability|Accepted|One fenced attempt, one matching remote marker and one confirmed receipt after database restart. Failure injection remains offline.|
|F · Genuine integration|Accepted|Jira returned HTTP 201. List and direct GET verified the exact internal comment, ID and author.|
|G · Confidentiality|Accepted|The owner saw the comment once as an agent. A separate customer-only session could access the request and see neither internal note.|
|H · Governance|Accepted|Personal synthetic sandbox, Free plan, one agent, runner stopped and permit withdrawn. The owner acknowledged the missing numerical bill estimate and accepted the isolation limitation for this run.|
|I · Engineering checks|Accepted|[Implementation CI](https://github.com/jayaBir/deploybridge/actions/runs/51589051165) passed regression, migration, restart, packaging, typing, lint and security checks.|

Production still requires verified provider-level isolation and independent human separation of duties. Separate API read-back is machine evidence. Acceptance grants no future write, paid service or deployment authority.

## Phase 5 portfolio acceptance

The owner accepted all gates below after independent engineering review of [implementation 0ddacfe](https://github.com/jayaBir/deploybridge/commit/0ddacfe475266c0bdd7810318c567fe4b4830d0e) on [PR #5](https://github.com/jayaBir/deploybridge/pull/5). This approval covers only the offline portfolio demonstration.

The reviewed [Windows job](https://github.com/jayaBir/deploybridge/actions/runs/52338720305/job/161876169658) passed 29 tests. The [Linux job](https://github.com/jayaBir/deploybridge/actions/runs/52338720305/job/161876170043) passed 150 tests, including real PostgreSQL checks. The browser walkthrough verified that both reviewer roles saw stale proposals without action buttons. B1 reconciled one simulated assignment after restart and denied a duplicate. A1 used the recording adapter. Follow the [B1 instructions](phase5.md) to reproduce the checks.

|Accepted gate|Verification|
|---|---|
|Profile and onboarding|Preview both signal paths per alias, reject wrong region or mapping, replay the same revision and reject stale updates|
|Evidence|Normalize to UTC, drop driver IDs, hold conflicting and unknown signals, shorten retention, hide and purge expired facts|
|Routing|At least 90% correct destinations over the four approved alias fixtures and zero inference requests by construction|
|Separation|Reject linked people, self approval, duplicate seats, changed roster, evidence revocation and expired approvals|
|Simulation|Expire grant between decisions, renew once, reconcile one effect across restart and suppress concurrent duplicates|
|Isolation|Deny foreign bearer and forged tenant, direct table access and mismatched worker region|
|Regional identity|Reject a shared, unmarked, foreign or contaminated installation before processing. Preserve stored data and withdrawn access on restart|
|Revision change|Retire pending and ready proposals with reason and no actions. Preserve votes and operation IDs, reconcile uncertain work and deny dispatch after membership change|
|Dashboard|Inspect role controls, timeline, evidence, approvals, receipt and redaction using the walkthrough|
|Regression|Windows unit, real PostgreSQL, earlier migrations, wheel smoke, typing, Ruff, scans and A1 recording lifecycle|

ServiceNow and OAuth remain simulated. Synthetic identities demonstrate the approval policy without establishing real-world separation of duties. Regional checks cannot certify residency or detect an identically named exact database clone. Unmarked installations need separate migration review. Refresh open dashboards after configuration changes. The server rejects stale decisions immediately. All earlier security controls and production limitations remain in force. Live dispatch stays disabled.

## Phase 6 zero-expenditure review

Independent review is pending. Reproduce the checks from the [local runbook](phase6-runbook.md). Use both workflows on the exact PR head. Any skipped mandatory test leaves that gate open.

|Gate|Evidence required|
|---|---|
|Terraform|Locked CLI and provider, formatting, validation and five plan-only mock cases. No real account or remote backend|
|Reproducibility|Two clean AMD64 builds from one commit yield equal image IDs. Load and run by ID with a read-only filesystem, non-root user and no capabilities|
|Restricted bootstrap|Actual PostgreSQL logins without admin or RLS bypass privileges, verified TLS, pgvector and profile markers. Unpinned Alder readiness fails. Valid pin permits retention only|
|Deployment|Release API accepts synthetic intake, worker completes one job, replacement containers return the same receipt. Reject cross-profile startup|
|Recovery|Restore a custom dump in an isolated local cluster. Verify one durable job, duplicate suppression, ledger and role denials. Separate SQL transaction rollback check|
|Application rollback|After a rejected rollout run the prior release image by ID against the restored schema and verify original incident, job identity and completion|
|Regression|All foundations checks including Windows, PostgreSQL, role and migration denials, browser, A1 and B1 lifecycle, security, typing and packaging|
|Cost and publication|Verify public repository, standard hosted runners and current GHCR billing policy. No write or package publication without separate owner approval|

Registry publication and pull-by-digest remain pending separate approval and are outside the local acceptance claim. AWS provisioning, ECS rollout and rollback, RDS deployment, snapshot recovery, IAM enforcement and cloud costs are deferred and unverified. No production or Phase 7 authorization follows.
