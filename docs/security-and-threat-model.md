# Threat model and verification

Assets include tenant identity, incident evidence, ticket credentials, approval authority and the audit record. Actors include external senders, authenticated staff, document authors, compromised connectors and privileged operators. The highest-impact failure is a valid credential being used for the wrong tenant or an unapproved action.

|Boundary and failure|Control|Required negative test|
|---|---|---|
|Internet to API: forged or replayed alert|TLS, per-source signing secret, timestamp window (proposed five minutes), digest and unique delivery ID, tenant quotas|Reject changed body or stale timestamp; duplicate valid event creates one incident|
|Browser to API: role or tenant confusion|OIDC claims validation, server-side grants, CSRF token, deny by default|Analyst cannot configure or approve; foreign incident, citation and job IDs disclose nothing|
|API/worker to DB or object store: isolation loss|Non-owner DB roles, forced RLS, composite keys, reset pooled context, scoped objects and regional isolation for B|Reuse a pooled connection across tenants, query matching vectors and request another tenant's object|
|Files to parser: unsafe input|Quarantine, allowlisted types, size/expansion limits, malware scan, isolated parser without outbound network, reject active content|Oversized or unsupported fixture stays unpublished|
|Retrieved text or connector reply to model: injected instruction or fabricated claim|Delimit untrusted text, strip secrets, minimize context, validate output schema and cited spans, allow abstention|A runbook requesting a ticket write cannot invoke dispatch; unsupported assertions fail review|
|Model to tools: unintended action|Typed allowlist, tenant-bound arguments, read-only investigation identity, no arbitrary URLs or commands|Reject unknown tool, foreign destination and model-supplied approval|
|Reviewer to dispatcher: stale or forged authority|Independent approvers, digest, destination and version binding, expiry, quorum and live grant checks|Replay old approval, edit payload, revoke role, self-approve or omit B's second reviewer; zero writes|
|Connector to enterprise: credential theft or repeated writes|Secret manager references, rotation, narrow scopes, outbound allowlist, reconciliation on uncertain result|Expired credential suspends safely; lost response cannot cause blind retry|
|Operations to telemetry/archive: disclosure or alteration|Redacted structured logs, limited audit readers, segregated archive account, retention-locked periodic manifests|Seed synthetic secret sentinel; check logs, traces, prompts and metrics for disclosure. Detect deleted or reordered events against archive|
|Build to release: vulnerable dependency|Lock dependencies, scan packages and images, review exceptions and restrict CI permissions|Block a release fixture with a disallowed vulnerability|

Audit design uses an append-only application role and ordered per-tenant digest chain, anchored by independently retained manifests. This permits verification after a database rewrite while keeping raw evidence deletable. Events after the last anchor remain exposed to privileged rewriting. Alert on missed anchors; proposed maximum interval five minutes. Limit audit content to pseudonymous IDs and decision metadata. Confirm retention and deletion windows with owners, including archive locks, backups and legal holds. Do not activate B until regional routing and storage tests pass.

## Trusted tenant context

Validate the OIDC signature against the configured issuer, audience and expiry. Map issuer/subject to a stable internal individual and active tenant membership. A tenant selector may choose among that person's current grants. A header, URL or body tenant ID alone proves no membership. API tokens resolve to one registered tenant and allowed sources. For webhooks, source ID selects a candidate registration; only a valid signature and fresh timestamp under its secret authenticate the mapped source. Reject mismatches before opening a domain transaction.

A narrowly privileged claim routine returns only assigned job ID, tenant, lease epoch and allowed capability to an authenticated worker identity. Derive worker context from the durable claim, never from a model argument or queued customer JSON. Verify active lease, worker type, tenant, region and capability at every transition. Scope retrieval to the incident service principal's permitted sources; reauthorize citations for each viewer. Distinct identities mean distinct internal people across linked accounts. Bind approvals to active role, person, tenant, destination, payload digest, version and expiry. Enforce configured separation from requester/proposer and never let one person fill both B seats.

For B, deploy region-specific credentials, endpoint allowlists and outbound network policy for generation, embeddings, reranking and telemetry. Reject unapproved routes, redirects and fallback endpoints before sending content. Test with a recording transport, denied endpoint and unavailable regional provider; expect zero outbound requests on denial. Keep external inference disabled until regional processing, retention and subprocessor terms are reviewed. These controls test routing and do not establish provider residency or regulatory compliance.

## Phase 2 evidence boundary

Only managers ingest. Worker context resolves the live owner, job and epoch inside PostgreSQL. Current tenant-visible runbooks and logs are scoped by the leased service. API findings are hidden when any cited chunk becomes inaccessible. The [operator guide](rag.md) details the restrictive extractor, data handling limits and local evaluation.

## Phase 2 evidence boundaries

Migration 0005 replaces the session-independent 24-hour ceiling with an owner-controlled 30-minute function shared by worker RLS and retrieval. Explicit incident links remain exclusive to that incident. Current revision, tenant, service, ACL and lease restrictions still apply. A deferred trigger with fixed search path checks persisted references against the full citation set and verifies claim quotes. Reader RLS compares the exact visible IDs with the declared set. Deployment uses the trusted migration role with full visibility. Runtime roles have no trigger execution or policy-edit privileges. Downgrading restores older, less restrictive policies and is for isolated recovery testing only.

Bounded untrusted text is filtered before inference. Pattern filters can miss sensitive content. Keep hosted trials synthetic. The model can propose a read-only diagnostic step but cannot execute actions. Citation integrity does not establish factual support.

## A1 authority boundaries

A1 runs a fixed graph of typed read operations. The model's schema exposes no tenant, URL, credentials, command, SQL, approval or dispatch tool. A worker under a live lease can publish findings and stage a proposal. Only the API role can call the decision routine with a server-authenticated lead distinct from the source and revising principal. A manager can request a bounded revision. The recording dispatcher has execute-only access to take and advance operations. It cannot write a decision. A non-login db_flow role owns fixed-search-path transition routines. FORCE RLS guards A1 tables. The API has no checkpoint or raw comment table access. Runtime logs and graph checkpoints exclude source text. Protect proposals, reasons and recorded comments as tenant data.

The workflow lock serializes decisions, revisions and dispatch. The send routine rechecks active membership, exact decision digest, approved version, fixed target, expiry and cited document accessibility under locks. An operation is unique per approved version. The local recording and its uncertain state commit together. Reconciliation never invokes send. Corruption of checkpoint storage may block progress but cannot grant operation authority. Local bearer credentials and the optional HMAC demonstration require an isolated development environment. Neither OIDC nor a live webhook is claimed.

## Phase 3 review corrections

The worker may propose an internal comment but cannot supply independent factual text. PostgreSQL reconstructs the expected comment from the finding, exact claim quotes and ordered chunk IDs. It checks source kind, current tenant-visible revision and checkout scope. The summary must match the observed log text or the fixed fixture heading. Hypotheses must match quoted runbook causes. Only the two existing manager revision suffixes are accepted. The insert trigger rejects a mismatch and the eligibility check revalidates the current proposal at approval and send, including proposals from before migration 0007. Exact text provenance cannot prove that source material is true.

The rejection-only path authenticates the duty lead, checks source and self-approval exclusions, locks the current version and records its stored digest. It grants no dispatch authority. It never returns a hidden body. The original review and selection routines are private to the non-login function owner. A rejection reason is visible to authorized workflow readers, so it must contain no sensitive evidence.

A poisoned checkpoint is untrusted input. Transaction savepoints contain graph errors, and workflow fault records contain only fixed codes and counts. Quarantine removes the workflow from selection. A blocked send cannot be retried through this path. An uncertain recording can only be reconciled, including after operator repair. Database outages remain a shared availability dependency.

## Sandbox boundary

A source-specific raw HMAC and registered database identity guard the relay. A valid event still cannot select a target. External credentials stay in a separate dispatcher-only file bound to the allowlisted target. The owner permit pins one proposal digest, operation and tenant. Fixed TLS gateway, validated path components and no redirects prevent endpoint substitution. Treat provider content as untrusted and keep it outside model context and checkpoints. Before fencing a send, check the authenticated active Jira account against the immutable target. Pin the verified credential for that attempt and reject any change before POST. Verify author, visibility, marker and exact text before publishing a receipt. A credential holder or compromised dispatcher could misuse its direct provider access or misreport a receipt. Require restricted project grants, independent read-back and revocation. A revocation after the final authorization transaction can race a started HTTP call. See [manual disposition](phase4.md).

## B1 regional simulation

The dedicated installer fails closed before migrating an existing unmarked volume. A protected deployment record binds the database name and sole tenant UUID. The regional guard takes a shared tenant catalog lock and locks the matching installation until transaction end. The API and regional worker recheck this binding on each data transaction. The shared A/B regression database remains deliberately unpinned. This protects against accidental volume reuse. It cannot attest physical location or detect an exact clone with the same name, and trusts the database administrator.

Changing the active revision retires pending and ready work under the same installation lock used by dispatch. The history entry records both revision numbers. Previously accepted votes cannot authorize a new revision. Uncertain work is excluded from invalidation so it can reconcile without another assignment. A withdrawn or changed approving membership prevents a new effect even if both votes were already recorded.

Trusted operator provisioning owns region, worker binding, renewal authorization and person identity. Only the API login may call bearer-scoped review routines. Only the dispatcher login may call the simulation and purge routines for its installation. Runtime logins have no direct B1 table privileges. Forced RLS allows only the internal non-login role, whose fixed-search-path routines enforce tenant joins. The migration owner remains trusted. An incorrect directory mapping can defeat real-world separation. The synthetic enrollment flag grants no roster edits.

Reject arbitrary paths, groups and playbook instructions. Parse a bounded allowlist CSV and discard the driver field before any persistence or hashing. No indexing, remote inference or prompt sees the export. Expiry and revocation suppress evidence access and block assignment. UI output uses text nodes. Sign out to clear loaded data. An already viewed page cannot revoke a viewer's knowledge. Local bearer fixtures require a trusted loopback host. Regional names and an internal network alone cannot certify residency. The adapter models a grant expiry and a lost reply without holding secrets or making provider calls.

## Phase 6 release and infrastructure

A compromised tag must not redirect runtime pulls. The manual publisher requires the tested main commit, refuses a known existing commit tag and verifies a digest pull. ECR uses immutable tags and ECS uses the digest. Registry operators and workflow writers remain trusted. No AWS identity is granted to CI. Do not expose private plans, environment values, state, dumps or logs through Git or Actions artifacts.

Regional endpoints, TLS hostname validation and the cloud profile marker constrain misrouting. The cloud-only migration adds a reader policy for the trusted migration owner on the deployment pin. Its transaction revokes A1 operations and assignment simulation from the dedicated maintenance identity. Regional application checks and RLS still apply. Production requires verified directory enrollment, a reviewed private administration path, tested restore isolation, secret rotation and real account controls. Logical regions cannot attest legal residency. See [operational controls](phase6-runbook.md).
