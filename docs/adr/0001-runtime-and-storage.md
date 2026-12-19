# ADR 0001 · Application and persistence
Proposed for review.

Use Python, FastAPI and Pydantic for typed ingress and structured tool contracts. Django offers an integrated admin but adds conventions beyond the first incident slice. A lightweight server-rendered dashboard with progressive enhancement avoids a separate SPA build and duplicated client state. Revisit a SPA if review interactions demand it.

Keep incidents, approvals, audit events and durable jobs in PostgreSQL; transactional integrity and row policies justify operating a database beyond SQLite. SQLAlchemy and Alembic add mapping and migration discipline at the cost of explicit transaction and migration review. Use one modular release with separately scalable API and worker processes. Separate microservices or a broker would add deployments and partial-failure modes before traffic warrants them. PostgreSQL polling consumes connections; measure queue age and contention before introducing a broker.

Queue decision: keep incident acceptance and initial scheduling in one PostgreSQL transaction. A broker plus Celery would add dual-write recovery, credentials and another service to operate. Leases, fencing and bounded polling are acceptable for this initial workload. Revisit after measuring queue age, connection pressure and database contention under expected load. See the [durable processing contract](../architecture.md) and [database isolation constraints](../data-model.md).
