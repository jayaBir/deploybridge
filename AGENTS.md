# Engineering agreement

Phase 0 permits repository setup and design documents only. Obtain explicit architecture review approval before committing or pushing and explicit authorization to start Phase 1. Never force-push. Keep credentials, private inputs and generated outputs outside Git. Use synthetic fixtures or document public data licenses. Require approval before adding a license, paid dependency, cloud resource or scope change.

For implementation, use typed Python, explicit module interfaces, versioned schemas and reversible or forward-recoverable migrations. Keep network I/O outside database transactions. Every tenant-owned operation takes trusted tenant context. Keep raw evidence out of traces. All external mutations require policy authorization and an independent human decision bound to their exact content.

For each change, run relevant pytest unit, integration and contract suites. Exercise migrations on a prior schema, denial paths and retry/restart behavior. Retrieval or prompt changes require versioned quality comparisons. Record commands, environment and actual outcomes. Update contracts, decisions and threat controls alongside behavioral changes.

At each phase boundary, map deliverables to the roadmap gate, attach reproducible evidence, disclose missing checks and obtain recorded owner sign-off. A design proposal, simulated response or skipped test is never deployment evidence.

## Phase 1 development baseline

Target CPython 3.12 on Windows and Linux. Package one installable application under src/deploybridge using pyproject.toml and a standard wheel build backend. Use uv for environments and commit uv.lock. CI uses uv sync --frozen and verifies lock freshness. Pin CI tool versions and container digests. Use pathlib, UTC timestamps and platform-neutral invocations through uv run; execute Windows unit tests in PowerShell.

Require Ruff format and lint, mypy on typed production modules, wheel build/import smoke, and pytest suites grouped as unit, integration, contract and end-to-end. Unit tests run offline with deterministic fakes. Linux integration CI starts real PostgreSQL with pgvector and exercises runtime roles, RLS, transaction boundaries, competing claims and lease expiry. SQLite is unsuitable for these gates. Migrate empty and prior-release databases to head, check schema drift and demonstrate downgrade or documented backup/restore recovery on disposable data. Run an end-to-end signed incident through review and a recording connector. Gate GitHub Actions merges on these checks, Windows smoke, secret scanning with Gitleaks and locked dependency scanning with pip-audit. Use read-only CI credentials and review time-limited exceptions. Keep live provider and sandbox evaluation separately authorized.
