# Simulated customer discovery

These are fictional discovery hypotheses for tabletop review. No interviews or measurements have occurred.

## A · Meadowline Retail

During checkout incidents, store support copies alerts into Jira Cloud while the on-call SRE searches JSONL service logs and Markdown runbooks. “Find the root cause” becomes a narrower requirement after asking what a responder can verify in ten minutes. Present a ranked hypothesis, event timestamps, matching runbook revision and a proposed internal incident comment. When evidence conflicts, request the missing checkout trace. A store outage must never trigger an automated restart.

Support analysts open investigations, SREs review evidence, a duty lead approves comments and a tenant admin controls service mappings. Integrate a signed alert relay, bounded read-only log export and Jira REST via a dedicated account with a scoped API token. Map store/service and severity aliases at onboarding. Run in a shared regional deployment with tenant policies. Strip shopper IDs and payment fields before persistence or inference. Proposed evidence retention is 30 days. Pilot targets are median review-ready time under 10 minutes and at least 25% less analyst effort than the manual baseline.

Acceptance scenario A1: deliver the same checkout alert twice, retrieve only checkout evidence, let the lead approve once and observe one Jira comment with its receipt. Assumptions include stable event IDs and an available no-charge sandbox. Confirm permitted Jira comment visibility, log time skew and who covers overnight approval.

## B · Alder Quay Logistics

Dispatch delays leave supervisors reconciling ServiceNow incidents with regional gateway logs. “Escalate critical incidents immediately” conflicts with restricted change authority. Notify the internal duty queue immediately and hold the external assignment change for two distinct approvals. Abstain if the evidence cannot distinguish a gateway fault from a carrier outage.

Dispatch analysts triage, a regional supervisor and security duty officer separately approve escalation, auditors inspect decisions and a regional admin enrolls integrations. Normalize approved CSV event exports in UTC, ingest versioned text playbooks and map depot aliases to ServiceNow assignment groups. Use OAuth 2.0 client credentials with a dedicated integration principal, subject to tenant support. Configure a dedicated regional database, storage and worker identity. Mask driver identifiers before indexing. Proposed evidence retention is seven days. Keep model traffic in the approved region or suspend inference.

Acceptance scenario B1: the supervisor approves, credentials expire and the security officer approves. Dispatch must revalidate both decisions, renew authorized credentials and record one assignment change. Reject a supervisor attempting both roles. Target at least 90% correct escalation destinations and zero out-of-region inference requests. Confirm OAuth grant availability, regional provider terms, duty roster, retention exceptions and audit retention before onboarding.

## Sandbox readiness and fallback

|Integration|Prerequisite and least-privilege probe|Unverified dependency and contingency|
|---|---|---|
|Jira Cloud|Customer admin supplies an authorized test site, synthetic ticket and scoped service identity. Limit project browse and add-comment permissions to the sandbox project. Confirm the API token grants only the required issue read/comment capability. Check internal comment visibility with a separate viewer.|Product edition, internal-comment endpoint, scopes, marker lookup and no-charge access need owner confirmation. If unavailable, use the recording adapter locally and seek an authorized alternate sandbox for the same incident-to-ticket demonstration.|
|ServiceNow|Admin supplies a sandbox instance, API access, enabled OAuth grant, client registration and restricted integration user. Limit table and field ACLs to reading the synthetic incident and changing its assignment group to an approved value. Verify denial on another table or field.|Grant support, ACL names, regional routing and reliable receipt lookup are instance-specific. Keep B simulated until its prerequisites can be demonstrated.|

Record admin authorization, sanitized request/response, independently read-back ticket state and operation ID for a genuine integration. Recording adapters return deterministic receipts and simulate expired credentials and lost responses. If neither sandbox is available, Phase 4 remains blocked. Any substitute platform or change to the approved A-first slice needs owner review.
