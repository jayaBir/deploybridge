# Backend foundations

Phase 1 runs one API and one polling worker over PostgreSQL 16 with pgvector available. Processing records a fixed simulated completion. The API and worker receive different database logins. Only the disposable bootstrap/test service receives the migration URL and seed tokens.

## Local development and demo

From the repository root on Windows or Linux, use CPython 3.12, uv 0.14.0 and Docker Compose v2. Generate credentials for a fresh development volume. Keep .env local. Existing volumes retain their original passwords.

```text
python scripts/local_env.py
uv sync --locked --python 3.12
docker compose build api
docker compose up -d api worker
python scripts/demo.py
docker compose exec -T db psql -U postgres -d bridge -c "select event,count(*) from bridge.audit group by event order by event"
docker compose restart db api worker
python scripts/demo.py --verify
```

Compose waits for database health. The init service creates runtime roles, applies Alembic and seeds Meadowline and Alder Quay. API listens on loopback port 8000. Open /docs for OpenAPI. Readiness queries the actual jobs table. Generate a fresh synthetic incident ID for a new demonstration on a previously used volume. Preserve the original ID when verifying a restart.

Use a separate Compose project and database for the destructive integration suite. In PowerShell set `$env:DB_NAME='bridge_test'`; in a POSIX shell use `export DB_NAME=bridge_test`. The test fixture checks both APP_ENV and the actual database name. Do not run a polling worker in the test project while testing competing claims.

```text
docker compose -p deploybridge-test up -d db
docker compose -p deploybridge-test run --rm init
docker compose -p deploybridge-test run --rm --no-deps test alembic downgrade base
docker compose -p deploybridge-test run --rm init
docker compose -p deploybridge-test run --rm --no-deps test pytest -v
uv run --frozen ruff format --check .
uv run --frozen ruff check .
uv run --frozen mypy
uv run --frozen pytest tests/test_unit.py
```

Migration 0001 installs the vector extension and eight tables. Downgrade drops the dedicated bridge schema and its data. Use downgrade only on disposable databases. Cluster login roles, extension and Alembic metadata remain for re-upgrade. Restore from backup for production rollback.

## Configuration and authority

APP_ENV accepts development, test or production. MIGRATION_URL, API_URL and WORKER_URL are separate postgresql+psycopg URLs. Local Compose derives them from independently generated ADMIN_PASSWORD, API_PASSWORD and WORKER_PASSWORD. The runtime roles are db_api and db_worker. The local identity seed consumes TOKEN_A_SOURCE, TOKEN_A_READER, TOKEN_B_SOURCE and TOKEN_B_READER. The seeds are synthetic. Invalid URL configuration emits the setting name only. Deploy behind TLS if exposed beyond loopback.

A random bearer credential maps to one server-side membership through its stored digest. A registered source may submit for its own source name. Readers may inspect the tenant's incidents and jobs. Both roles use the same tenant-scoped reads. The raw bearer is bound as a transaction-local setting with bind parameters; RLS independently resolves the digest for that transaction. This design prevents a database client from gaining tenant access by assigning an arbitrary tenant UUID. Role and token revocation take effect upon the next lookup. Enterprise OIDC, token expiry and automated secret rotation require later integration. Protect SQL diagnostics and keep parameter tracing disabled.

Source delivery, incident, initial job and corresponding audit rows share one transaction. An advisory transaction lock serializes one source namespace. Unique event and key constraints persist replays across app restarts. Jobs move from pending or due retry to running. Claims use SKIP LOCKED. Ownership, epoch and a live lease govern renewal and completion. Expiry schedules retry after exponential backoff or terminates the fifth attempt. Tests advance stored deadlines in a disposable database to reproduce a crash without timing races. The worker holds no direct table privileges. Narrow security-definer routines owned by the non-login scheduler role operate across tenants on jobs and audit only.

Audit records carry server correlation, tenant, incident and job identifiers. Each lifecycle mutation commits with its audit event. Application roles lack update/delete privileges on audit. A database administrator can change history; independent anchoring and retention-locked storage are deferred. HTTP request logs contain a generated request ID and response status. No user-supplied text or token is required in a log entry.

## Integrity migration 0002

Upgrade with `alembic upgrade head`. PostgreSQL validates existing leases and composite references during upgrade. Inconsistent historical rows abort the transaction for inspection. The migration preserves valid rows. Downgrading to 0001 removes these protections and restores the original grants.

The API may supply only tenant, incident and correlation when creating a job for its registered source. PostgreSQL supplies pending state and execution defaults. Queue routines own transitions. Running jobs require both lease fields and all other states require both fields empty. Delivery references include the registered source. Audit references include the incident and its exact job. Intake may append acceptance, duplicate and creation events. The scheduler may append claim, retry, completion and failure events. Neither runtime role can edit audit history.
