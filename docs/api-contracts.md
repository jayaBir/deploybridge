# Proposed HTTP contracts

JSON over HTTPS under /v1. Human sessions use enterprise OIDC and same-origin CSRF protection. Machine clients use scoped credentials mapped to one tenant. Webhooks resolve tenant through the registered source and verify the raw signed body before parsing. Never trust a tenant field to establish identity.

|Method and path|Input → result|
|---|---|
|POST /v1/incidents|Idempotency-Key plus source, event_id, service, severity, occurred_at and redacted description → 202 incident_id, run_id, status_url|
|POST /v1/webhooks/{source_id}|Signature, timestamp and native event envelope → same normalized acceptance result|
|GET /v1/incidents|Scoped cursor, service and status filters → page of incident summaries and next_cursor|
|GET /v1/incidents/{id}|→ state, findings with citation IDs, gaps, proposed action and permitted decisions|
|GET /v1/evidence/{id}|→ authorized excerpt, revision, span and source timestamp or expiry status|
|POST /v1/documents|Admin multipart file plus ACL and service → 202 ingestion_id; GET /v1/ingestions/{id} returns publication or rejection status|
|POST /v1/proposals/{id}/decisions|If-Match version, decision, digest, reason and idempotency key → 201 decision_id and current review state|
|GET /v1/config|Admin → redacted current mapping and revision|
|PUT /v1/config|Admin, If-Match, region, mappings, policy and secret references → validated revision; activation requires onboarding review|

Example normalized event:
```json
{"source":"checkout-relay","event_id":"sim-41","service":"checkout","severity":"high","occurred_at":"2026-01-10T12:00:00Z","description":"Timeout count exceeded threshold"}
```

Respond 200 for an identical replay, 409 for a key reused with different content or a closed proposal, 412 for a stale version, 401 for invalid identity, 403 for denied operations, 404 for inaccessible object IDs, 422 for invalid schema and 429 with Retry-After for throttling. Error envelope contains code, safe message and request_id. Persist before acknowledging ingress. Never expose credential values, stack traces or raw prompts. Connector interface defines collect_context, prepare_action, execute_approved and reconcile. Preparation is side-effect free. Execution requires an operation ID and a current authorization record.

## Replay and dispatch semantics

For machine intake, resolve registered source under its authenticated tenant; for webhooks use the verified source and native event ID as the key. Fingerprint the validated, versioned normalized event using SHA-256 of canonical JSON, normalizing timestamps to UTC and excluding delivery signatures and retry timestamps. Compare the digest on either event-ID or request-key collision. Return the existing incident and run for identical content, 409 for conflicting content or incompatible key mappings. Bind a fresh alias key for an identical event in the same transaction. Never acknowledge a partially committed delivery.

Persist a generated operation UUID once per approved proposal version. In one transaction lock the proposal, validate distinct current approvers and policy, then create the unique outbox entry. Atomically claim pending dispatch by conditional transition to sending, recording epoch and operation UUID. Recheck authority at send time. Use the same UUID as the provider idempotency key when supported, or attach a searchable marker when permitted. On loss of response or a crash after claim, mark uncertain and enter reconciliation. Confirm a matching remote receipt, or retry only with documented provider replay protection or definitive absence and no outstanding sender. If indeterminate, require an operator to record the resolution. A local uniqueness constraint guarantees one local intent; remote execution guarantees depend on the connector.

## Phase 2 implementation

The [implemented API](rag.md) accepts bounded JSON text and runs ingestion inline. A published receipt returns 201. A failed embedding returns 503 with a status Location. The proposed multipart asynchronous contract remains deferred. GET /v1/incidents/{id}/findings returns the current authorized finding. GET /v1/evidence/{id} resolves normalized offsets.

## Phase 2 findings

GET /v1/incidents/{id}/findings exposes claims with kind (observation or hypothesis), quote and citation (chunk UUID). The top-level citations array lists the distinct selected chunks. Resolve them via GET /v1/evidence/{id} for version and offsets. A finding with any inaccessible citation returns 404. Aliases do not cross the model boundary into the API. Historical findings without claim mappings return an empty claims list. New investigation abstentions have insufficient=true, review_required=true, an abstention_reason code and empty claims, probable_causes and citations. The evidence-policy-v3 model marker means no inference ran. A model-selected abstention or exhausted validation retains actual model identity and token usage. Legacy findings default to review_required=false and abstention_reason=null. The flag requests human review without assigning a reviewer or implying that review occurred. Operational failures continue through job retry handling and do not publish an evidence verdict.

## A1 implemented local API

Use the existing signed-in bearer roles. The optional Compose A1 overlay additionally requires X-A1-Signature on POST /v1/incidents. Supply lowercase HMAC-SHA256 hex over the canonical event encoded as UTF-8, with sorted JSON keys, compact separators and UTC ISO timestamp with offset. The shared development key is generated locally. The signature is an additional demonstration check. Production webhook protocols are outside this scope.

|Method and path|Semantics|
|---|---|
|GET /v1/incidents/{id}/workflow|Reader, manager or lead. Returns the current state, version, decision identity and reason, ordered transitions, operation and receipt reference.|
|GET /v1/incidents/{id}/proposal|Returns version, digest and action when the finding remains visible.|
|POST /v1/incidents/{id}/decisions|For approval or revision, echo the complete proposal unchanged. Supply decision and a nonblank reason up to 500 characters. A lead may approve or reject. A manager may revise with the reason Review requested or Escalate for review.|

The digest covers the PostgreSQL UTF-8 jsonb text representation of the schema-1 action including incident, expiry, destination, comment body and version. Echo the server digest. Approval expires 30 minutes after proposal creation. The incident and proposal version identify an immutable decision. Identical decision replay returns 200, first decision 201, changed choice or reason 409, stale or mismatched proposal 412, expired version 409, invalid input 422, forbidden role 403 and inaccessible resource 404. A revision cancels pending dispatch and creates a new immutable proposal requiring fresh approval. Rejection and dispatch are asynchronous. Poll workflow status.

The workflow response includes failures, fault and operation_state. A duty lead may reject a waiting proposal with version, decision and reason alone. The server resolves the immutable digest while holding the workflow lock. If action and digest are provided, both must match. Omitting only one field, or omitting either for approve or revise, returns 422. This path does not grant access to a hidden proposal.

## Signed Meadowline relay

POST /v1/webhooks/meadowline accepts the existing Event JSON envelope from the registered checkout relay. This is a DeployBridge alert relay protocol, not a native Atlassian webhook. Set X-Bridge-Time to ten ASCII Unix seconds digits. X-Bridge-Signature is the lowercase hex HMAC-SHA256 of ASCII `v1.meadowline.{timestamp}.` followed by the exact raw body bytes. Reject duplicate headers, timestamp skew over 300 seconds, bodies over 32768 bytes and tenant headers. Validate the signature before parsing. Event.source must be relay. The source credential resolves tenant through bridge.identity and must match the provisioned tenant. Re-sign retries with the same event_id. First commit returns 202, equivalent replay 200 and conflicting reuse 409.

Schema 2 extends the immutable proposal with jsm (cloud, issue, ticket, account), operation UUID and public=false. The exact wire body is action.body followed by one LF and `[DeployBridge:{operation}]` with the canonical UUID. The marker prefix is reserved. Echo the complete action and digest. Workflow adds connector_fault and a verified jsm/{commentId} reference. See [sandbox limits](phase4.md).

## B1 offline contract

All data endpoints require an existing bearer and current roster mapping. Tenant comes from the authenticated session. The public /dashboard shell contains no incident data. GET /v1/b1 returns role, revision and queue with pinned evidence, decisions, history and verified simulated receipts. GET /v1/config requires enrollment authority.

POST /v1/config/preview accepts the strict regional profile with integer If-Match (initially 0). Review the returned replay and proposed digest. PUT /v1/config repeats the same body and header with X-Review-Digest. This offline profile has no secret input. POST /v1/b1/import takes JSON with one content string containing the exact [CSV contract](phase5.md), at most 32,768 characters and 100 rows. Rows return pending, hold or duplicate. POST /v1/b1/{ticket}/decision accepts digest and boolean approve. The server derives the seat and person. Unauthorized, stale or conflicting transitions return a generic 409. Malformed bodies return 422. No HTTP route triggers dispatch or fault injection.
