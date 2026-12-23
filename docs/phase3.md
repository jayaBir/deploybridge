# Phase 3 · Meadowline A1 operator guide

## Closure and operating limits

Independent engineering review accepted [gates A–I](acceptance-criteria.md#phase-3-local-acceptance) for the local demonstration. The [approved implementation run](https://github.com/jayaBir/deploybridge/actions/runs/51330493708/job/158576169316) passed 90 tests. After restart the approved path moved through uncertainty to one reconciled local receipt. The rejected path produced zero writes.

The scripted reviewer and deterministic generation fixtures exercise control flow without measuring human decision quality or model accuracy. A damaged checkpoint requires manual repair from a trusted backup. Keep uncertain operations isolated until reconciliation is possible. The receipt guarantee applies only to the local PostgreSQL recording adapter. Production readiness and external ticket delivery remain unassessed.

Scope is one local checkout service and one synthetic internal ticket, MEADOW-1. LangGraph, PostgreSQL, pgvector, role checks and transactions are real. The demonstration uses hash-384-v1, fixture-extract-v1, synthetic identities, a scripted duty-lead request and a local recording adapter. No live mutation, genuine model inference, customer impact or human judgment is represented by this demo. The [Phase 2 evaluation](phase2-review.md) remains separate. LangGraph 1.3.6 and langgraph-checkpoint 4.4.2 are locked in uv.lock.

## Reproduce on an isolated project

Use Docker Compose and Python 3.12. Start from a fresh disposable project with an unused port. Never use the test profile against valuable data. The test suite truncates synthetic rows. In PowerShell, from the repository root, run the following.

```powershell
$env:COMPOSE_PROJECT_NAME = 'deploybridge-a1-demo'
$env:DB_NAME = 'bridge_test'
$env:API_PORT = '18136'
python scripts/local_env.py
docker compose build api
docker compose --profile a1 -f compose.yaml -f compose.a1.yaml up -d api worker dispatcher
python scripts/a1_demo.py
docker compose --profile a1 -f compose.yaml -f compose.a1.yaml restart api worker dispatcher db
python scripts/a1_demo.py --resume
docker compose exec -T db psql -U postgres -d bridge_test -c 'select operation,destination from a1.comments'
docker compose exec -T db psql -U postgres -d bridge_test -c 'select reference from a1.receipts'
docker compose --profile a1 -f compose.yaml -f compose.a1.yaml down
```

The first invocation verifies signature denial and sends two signed synthetic alerts twice. Both should have one persisted proposal, a completed analysis job, no operation and no receipt. The second invocation authenticates a synthetic lead, approves one and rejects the other. Both decisions are replayed. Expect one local recorded comment and one matching receipt. The rejection has no operation. The API audit history for the successful path is waiting, approved, uncertain, completed. The rejection path is waiting, rejecting, rejected. To inspect by hand before the second invocation, use the endpoints in [API contracts](api-contracts.md) with the reader and duty-lead identities. Do not log bearer or signature keys.

Default Compose still runs the Phase 1 simulation. The A1 overlay enables a local signature check and graph worker. Only the dispatcher gets the dispatch URL at runtime. Never mix worker modes on a live queue. Drain the original workers first. The graph reuses the Phase 2 provider selection without changing generation prompts, ranking or model weights. The optional Qwen provider requires a separately authorized environment. Keep inference disabled on restricted devices.

## Recovery and migration

Bootstrap local roles before upgrading. Migration 0006 follows 0005. It preserves existing incidents and findings and adds the A1 schema, target configuration and lead role. The local seed maps only tenant A checkout. The isolated CI database exercises downgrade to base, upgrades through 0001, 0002, 0004, 0005 and 0006, then head and reseeding. Downgrading 0006 removes A1 records, mappings and lead memberships. Stop services and back up the full database and role configuration before downgrade. Restore the matching snapshot and binaries for recovery. Existing Phase 2 incidents are not automatically proposed.

Analysis recovers by recomputation under a new epoch until the atomic finding and checkpoint commit. LangGraph uses an invocation-local InMemorySaver as a buffer. The worker persists the native checkpoint including channel values, versions, metadata and thread ID in PostgreSQL at the interrupt. Raw evidence remains outside the graph state. Approval waiting requires no lease. The dispatcher reconstructs the review node from that checkpoint and supplies Command(resume=...) from a locked domain row. Revisions reuse the incident-level interrupt. The current immutable proposal, digest and decision are always resolved again by PostgreSQL.

The dispatcher holds a short row lock through each local recording transition. No network request runs inside this transaction. A crash before commit rolls back the recording. A committed recording enters uncertain until a separate transaction looks up the operation and verifies its body and destination. Only a match produces a receipt. An indeterminate lookup enters manual review. An expired, rejected or blocked action cannot send. Checkpoints cannot grant approval. This local transactional design does not guarantee exactly-once effects in an external ticket system.

## Review boundaries

Use the workflow history, exact proposal and finding to diagnose a denial. Check the current lead membership, proposal version, expiry and published evidence revision. Never patch a checkpoint or clear an uncertain operation to retry a send. Manual-review and needs-evidence states require operator follow-up. There is no automatic re-ingestion trigger, external reconciliation, production identity provider or tamper-proof archive in this slice.

## Recorded walkthrough

The [first hosted A1 demonstration](https://github.com/jayaBir/deploybridge/actions/runs/51277695644/job/158397445709) ran on Ubuntu 24.04 with CPython 3.12 and the locked wheel environment. Both proposal digests and incident IDs matched across the Compose restart. The approving replay completed with local receipt recording/cf3efd1c-6a0b-414b-91c3-59ce3baa07c7. The rejected incident had no operation or receipt. SQL checks confirmed one comment and one receipt across both cases. This was a simulated reviewer and ticket system.

On the isolated local Compose bridge_test database the downgrade and upgrades through head, pytest -q and python scripts/evaluate.py passed. The original suite with the first nine A1 tests passed 76 tests. The two additional manual-review and checkpoint-authority tests passed in a targeted run. Windows application control blocked the local pytest launcher. The Windows CI job runs the offline suite separately. See the PR checks for the combined final run.

## Dispatch isolation and safe closure (0007)

Read GET /v1/incidents/{id}/workflow for state, version, failures, fault, operation and operation_state. Each dispatcher locks a workflow before starting a savepoint. A failed graph attempt rolls back all work inside the savepoint, including a tentative local recording. The dispatcher keeps the lock while it commits the failure classification. A missing or invalid checkpoint or invalid graph state routes directly to manual_review with invalid_checkpoint. Other recoverable exceptions get one retry at lower priority. The second failure routes to manual_review with dispatch_failure. A successful transition clears the transient counter. If the database itself is unavailable, the loop logs a fixed warning and backs off. No per-row fault can be recorded until the database is writable again.

For a quarantined pending send, the outbox is blocked. Inspect the authorized decision and operation history before intervention. **Never reset an uncertain operation to pending or approved.** If operation_state is uncertain, preserve its ID and recorded data. A trusted database operator must verify the original tenant, incident, proposal version and operation, restore the matching waiting checkpoint from a known-good backup under the workflow lock, and return only that quarantined workflow to uncertain for reconciliation. Check the matching receipt and single comment. Without reliable evidence leave the workflow isolated. There is no runtime repair endpoint or automatic resend.

When evidence becomes inaccessible, the proposal and finding remain hidden. A duty lead can close a still-waiting proposal using only the current workflow version. For example, send the following JSON to POST /v1/incidents/{id}/decisions with the lead credential.

```json
{"version":1,"decision":"reject","reason":"Evidence access withdrawn"}
```

Use the actual version from the status response. Never paste revoked evidence into a reason. The server binds the stored digest and records rejection without exposing the comment. Approval and revision still require the exact action and digest plus accessible evidence.

Migration 0007 follows 0006. Apply it with the existing Alembic migration role before deploying these API and dispatcher changes. Downgrade removes the failure fields and reinstates the previous transition routines. It leaves manual-review states closed and does not turn uncertainty into a pending send. Preserve a trusted backup before rollback.
