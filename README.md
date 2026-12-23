# DeployBridge

**Phase 3 is accepted for the local Meadowline A1 demonstration.** All [nine gates](docs/acceptance-criteria.md#phase-3-local-acceptance) passed independent engineering review. Follow the [operator guide](docs/phase3.md) to pause a LangGraph investigation, restart services and exercise approval and rejection with a scripted reviewer, deterministic fixtures and a local recording adapter. No live ticket system is connected.

**Phase 2 accepted for portfolio demonstration.** See the [review results, limitations and acceptance matrix](docs/phase2-review.md). DeployBridge is a proposed incident investigation workspace for on-call teams. Given an alert, an investigator should be able to inspect supporting log events and runbook passages, correct the diagnosis and authorize a specific ticket update. Both customers are simulated. Measured results cover synthetic trials only. Production performance remains unverified.

Start with the [discovery cases](docs/customer-scenarios.md) and [requirements](docs/requirements.md). Follow an investigation through the [architecture](docs/architecture.md), [data model](docs/data-model.md) and [API contracts](docs/api-contracts.md). Review the [threat model](docs/security-and-threat-model.md), [evaluation protocol](docs/evaluation-strategy.md), [decision records](docs/adr/) and [acceptance gates](docs/acceptance-criteria.md). The [roadmap](docs/roadmap.md) orders the implementation. See [engineering instructions](AGENTS.md) before changing scope.

See the [local Phase 1 runbook](docs/backend-foundations.md) for setup, validation and the synthetic incident demonstration.

See the [Phase 2 operator guide](docs/rag.md) for ingestion, claim-scoped retrieval, evidence citations and the local evaluation protocol.
