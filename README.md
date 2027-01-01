# DeployBridge

**Phase 6 is under review for a zero-expenditure demonstration.** Follow the [local release and recovery drill](docs/phase6-runbook.md) and [acceptance criteria](docs/acceptance-criteria.md#phase-6-zero-expenditure-review). Terraform uses mock plans. GHCR publication needs separate approval. Genuine AWS deployment and RDS recovery are deferred and unverified.

**Phase 5 accepted for the portfolio demonstration.** The [Alder Quay operator guide](docs/phase5.md) covers regional onboarding, the duty desk, two-person approval and a simulated ServiceNow assignment. Both Phase 5 demonstrations run offline. Live dispatch remains disabled. See the [acceptance record and limitations](docs/acceptance-criteria.md#phase-5-portfolio-acceptance).

**Phase 4 accepted for a single-operator portfolio demonstration.** A signed synthetic checkout alert delivered twice produced one investigation. Deterministic fixtures generated the proposal. After the owner approved it as duty lead, DeployBridge posted one genuine internal comment to a personal Jira Service Management Cloud sandbox. The owner saw it once as an agent and confirmed it was hidden from a customer who could open the request.

See the [sanitized execution evidence](docs/phase4-evidence.md), [nine accepted gates](docs/acceptance-criteria.md#phase-4-single-operator-acceptance) and [operator guide](docs/phase4.md). Live dispatch is off. The demo does not establish production readiness, independent human review or provider-level project isolation.

**Phase 3 is accepted for the local Meadowline A1 demonstration.** All [nine gates](docs/acceptance-criteria.md#phase-3-local-acceptance) passed independent engineering review. Follow the [operator guide](docs/phase3.md) to pause a LangGraph investigation, restart services and exercise approval and rejection with a scripted reviewer, deterministic fixtures and a local recording adapter. This local path makes no live ticket requests.

**Phase 2 accepted for portfolio demonstration.** See the [review results, limitations and acceptance matrix](docs/phase2-review.md). DeployBridge is a proposed incident investigation workspace for on-call teams. Given an alert, an investigator should be able to inspect supporting log events and runbook passages, correct the diagnosis and authorize a specific ticket update. Both customers are simulated. Measured results cover synthetic trials only. Production performance remains unverified.

Start with the [discovery cases](docs/customer-scenarios.md) and [requirements](docs/requirements.md). Follow an investigation through the [architecture](docs/architecture.md), [data model](docs/data-model.md) and [API contracts](docs/api-contracts.md). Review the [threat model](docs/security-and-threat-model.md), [evaluation protocol](docs/evaluation-strategy.md), [decision records](docs/adr/) and [acceptance gates](docs/acceptance-criteria.md). The [roadmap](docs/roadmap.md) orders the implementation. See [engineering instructions](AGENTS.md) before changing scope.

See the [local Phase 1 runbook](docs/backend-foundations.md) for setup, validation and the synthetic incident demonstration.

See the [Phase 2 operator guide](docs/rag.md) for ingestion, claim-scoped retrieval, evidence citations and the local evaluation protocol.
