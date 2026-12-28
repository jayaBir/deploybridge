# Logical data model

|Relation|Identity, links and invariants|
|---|---|
|Tenant, PrincipalRole, ConfigRevision|Tenant owns role grants, region, active configuration and secret references. Revisions are immutable.|
|Incident, Delivery|Unique tenant/source/event ID and payload digest. Delivery points to incident. Changed payload under the same key conflicts.|
|LogEvidence|Tenant, incident, source event ID, observed time, redacted excerpt, expiry.|
|DocumentRevision, Chunk|Source, content digest, ACL, revision and publication state. Chunks reference revision and carry span, service, text index and versioned embedding.|
|Run, Checkpoint, Job|Run links incident, policy and model versions. Store state, step sequence and validated result. Job carries lease expiry, attempt and next eligible time.|
|Finding, Citation|Finding belongs to run. Citation resolves a log ID or chunk revision and span. Preserve source expiry status.|
|Proposal, Decision|Versioned canonical payload, destination, digest and expiry. Unique decision per proposal version and principal. Rejection closes version.|
|Outbox, Receipt|Unique dispatch operation per approved version. Track pending, sending, uncertain or confirmed. Receipt holds provider reference and timestamp.|
|AuditEvent|Ordered tenant sequence, actor, transition, object ID, digest, previous digest and timestamp.|
|EvaluationCase, EvaluationResult|Isolated corpus version, expected evidence and action, run manifest, scores and review labels.|

Use composite tenant/object foreign keys, transaction-scoped tenant context and forced row-level security. API roles cannot bypass policies or own tables. Serialize proposal decisions and outbox creation under a row lock, with a uniqueness constraint as a second guard. Fence expired worker leases with a monotonically increasing lease version. Object storage keys include tenant and revision, with narrowly scoped access. Payloads expire independently of minimal audit metadata. Record deletion of chunks, embeddings, objects and derived summaries. Backups age out on a documented schedule and restoration reapplies deletion tombstones.

## Isolation and uniqueness constraints

Tenant is the root. Scope every customer-bearing relation above, including grants, connector credential references, jobs, checkpoints, decisions, receipts and audit rows, by non-null tenant_id. Every parent exposes UNIQUE(tenant_id, id); every tenant-owned child references that pair. Isolate offline evaluation in a separate database with synthetic tenant partitions. Keep identity and source registration lookup behind narrow control-plane functions.

Enable and FORCE RLS on all tenant tables. Apply matching USING and WITH CHECK policies to reads and mutations against the transaction tenant. Missing context denies access. After authenticating, begin a transaction and set tenant context with parameterized set_config using transaction-local scope. Commit or roll back before returning a pooled connection; establish context anew for every transaction, including workers. Treat the application setting as trusted server state: never expose arbitrary SQL or accept a caller-selected setting. Apply tenant and ACL predicates inside both full-text and vector candidate queries before ranking or LIMIT.

Use a non-login schema owner and separate migration identity with temporary DDL access; exclude migration credentials from runtime. API, analysis and dispatch use separate non-owner, non-superuser roles without BYPASSRLS or schema creation. Give the claim routine a fixed search path, minimal queue-only privileges and explicit EXECUTE grants. Keep cross-tenant scheduling metadata separate from evidence.

Enforce unique delivery identity (tenant, source, event_id), intake key (tenant, source, idempotency_key), initial job (tenant, incident, step, generation), decision (tenant, proposal_version_id, person_id) and operation (tenant, proposal_version_id). Both intake uniqueness checks must resolve to the same incident when both already exist. Reject collisions transactionally.

## Phase 3 relations

Migration 0006 adds bridge.targets for the synthetic checkout mapping. The a1 schema keys flows by tenant and incident with a composite reference to the finding. Checkpoints and transition history reference the workflow. Proposals retain each immutable version. Decisions reference the exact proposal digest and principal. Outbox rows can reference only an approving decision and hold one unique operation per version. Comments and receipts form a tenant-scoped operation chain. Only transition functions can mutate these rows at runtime. History records local transition order. It is not an externally anchored audit log.

## Phase 4

Migration 0008 adds an optional all-or-none sandbox mapping to bridge.targets. The proposal trigger binds its target and random operation before digest computation. The approving outbox inherits that UUID. Forced-RLS a1.remote references the tenant and outbox operation, retaining a monotonic epoch, due time, irreversible posted_possible flag, sanitized fault and verified reference. The dispatcher uses definer routines only. Recording comments and receipts remain local. No credential or response body is stored in the new table.

## Schema 0009

One B1 installation per worker login binds an operator-managed roster to existing tenant memberships. Each roster entry links an account to a stable person and seat. Profiles are append-only by tenant and revision. Cases use tenant and synthetic incident number as durable identity. The operation UUID and digest bind ticket, tenant, destination, submitter person, deadline, normalized evidence and exact profile (including playbook). Evidence has a separate deletion deadline. Decisions are unique per ticket by seat, person and principal. History records actor and transition time. The simulated assignment ledger enforces one effect per tenant ticket and one operation UUID. The dashboard exposes a receipt only after verified recording. Expired evidence leaves a ticket tombstone preventing replay as new work.
