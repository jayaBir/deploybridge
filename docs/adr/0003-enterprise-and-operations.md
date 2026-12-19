# ADR 0003 · Integrations, deployment and operations
Proposed for review.

Use narrow REST adapters and signed ingress relays. Polling is a fallback when a source lacks authenticated delivery, with higher latency and API use. API tokens simplify A's pilot but require rotation. B's OAuth flow reduces long-lived access-token exposure and adds renewal state. Persist idempotency, reconciliation and rate budgets per connector. A managed integration hub adds subscription cost and an additional data recipient.

Use Docker Compose locally. Proposed production uses Terraform, GitHub Actions and AWS ECS Fargate, RDS and S3. A VM costs less at small load but shifts patching and recovery to the team. Managed database, networking, backups and idle tasks introduce recurring charges. Review estimates before provisioning. Kubernetes is optional only after scheduling or tenancy needs exceed ECS capabilities.

Structured logs and OpenTelemetry spans correlate worker steps with requests. Export bounded metrics to Prometheus and Grafana locally during reliability testing. Managed telemetry is an alternative where staffing outweighs ingestion cost. Sample traces, redact payloads and avoid tenant IDs as unbounded metric labels. Use pytest for unit, database integration, API contract, approval denial, end-to-end and failure-injection suites; provider fixtures reduce cost but require a genuine sandbox contract check before declaring integration readiness.

Choose connector-specific reconciliation because a local transaction cannot atomically commit a remote ticket change. Treat a lost acknowledgement as an unknown outcome. Require provider-supported replay safety, definitive reconciliation, or manual disposition. Prefer a recorded fixture over expanding production permissions to obtain a test environment. Fixtures cannot satisfy the Phase 4 genuine integration gate.
