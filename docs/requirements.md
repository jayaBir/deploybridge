# Requirements baseline

The incident is the unit of work. The product owner owns outcome targets, the on-call lead owns operational acceptance and the security owner approves identity, retention and provider boundaries. Discovery assumptions await simulated stakeholder review.

|ID|Required platform behavior (delivery order below)|Acceptance evidence|
|---|---|---|
|R1|Authenticate ingress, resolve tenant, normalize event and persist exactly one incident per source event|Replay and mismatched identity contract cases|
|R2|Collect bounded logs and retrieve published runbook revisions scoped to tenant, service, ACL and time|Ranked evidence IDs and isolated retrieval tests|
|R3|Return structured hypothesis, confidence rationale, citations, gaps and proposed next step|Held-out labeled cases and abstention cases|
|R4|Persist resumable workflow and exact proposed ticket mutation. Require independent authorized approval before dispatch|Crash, rejection, stale approval and reconciliation traces|
|R5|Support tenant-specific mappings, credential references, review rules, retention and onboarding validation|Replay A1 and B1 from discovery|
|R6|Expose incident queue, evidence viewer, review controls and configuration preview to authorized roles|Role-specific end-to-end walkthrough|
|R7|Enforce data boundaries, record decisions, monitor quality, latency and per-tenant cost|Security denial matrix and evaluation report|

First vertical slice uses A, one service, one log format, one runbook and one comment action. Use local fixtures through orchestration, then verify a genuine ticket integration in Phase 4. The two-customer demonstration adds B's distinct approval and deployment profile. Optional work includes learned reranking, additional connectors, Kubernetes and new action types. Infrastructure remediation is outside the approved design.

MVP exit requires one complete Meadowline investigation, cited summary, independent decision and verified sandbox ticket update. Customer B's deployment, onboarding UI and dual-role demonstration extend that completed slice. If external access is delayed, local development may use recording fixtures; the genuine integration gate stays open.
