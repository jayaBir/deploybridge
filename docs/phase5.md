# Alder Quay Logistics · B1 operator guide

Phase 5 is [accepted for the portfolio demonstration](acceptance-criteria.md#phase-5-portfolio-acceptance). Use synthetic data only. The B1 provider, OAuth grant, renewal, assignment and receipt are PostgreSQL simulations. The two-person demonstration exercises distinct synthetic people. It supplies no human approval or provider evidence. A1 retains its separate recording demo and the [historical Jira sandbox evidence](phase4-evidence.md). Leave live connectors disabled.

## Regional installation

Use only a fresh empty database or the original verified regional installation. Before role setup or migration, the installer rejects populated unmarked databases, including old B-only volumes and the A/B regression stack. Schema 0010 pins the tenant UUID and database name during first regional enrollment. Reopening that installation skips identity seeding, including previously withdrawn roles. Readiness, authenticated data access, worker selection, purge and simulated assignment check the sole tenant, pin, name, region and worker login. Stop on a mismatch. Preserve the volume and inspect the deployment settings with the database owner. Never rename a tenant, clear records or insert a pin to force adoption. An older deployment needs a separately reviewed migration or a fresh isolated demo.

Changing the configuration atomically retires pending and ready proposals. Load the queue again after another operator changes the revision. Retired cards show STALE and a configuration-change reason without approval or rejection controls. An older open page cannot submit a stale decision successfully. Previous votes, operation IDs and audit events remain. Uncertain operations still permit receipt lookup against the original assignment only.

Use an existing development environment from the [foundation guide](backend-foundations.md). Keep its local inputs outside Git. Reserve a fresh project name and volume. In PowerShell at the repository root run

```powershell
$env:API_PORT = "18158"
docker compose -p alder-demo -f compose.yaml -f compose.alder.yaml up --build -d db api alder
```

The overlay selects an internal database and simulator network, project-local PostgreSQL storage, B-only bootstrap and a separate simulator process with the local dispatcher login. Only the API joins a second bridge for loopback port publishing. The API restricts HTTP paths. The dispatcher login is dedicated to that database installation. No global analysis worker, model traffic, Jira dispatcher or external ServiceNow endpoint is needed. Never attach an existing shared data volume. The shared regression profile intentionally seeds A and B together for denial tests. The regional label eu-west-1 is synthetic and supplies no geographic attestation.

Open [the duty desk](http://127.0.0.1:18158/dashboard). Enter the corresponding existing local fixture bearer privately. Use Sign out between roles. Reload the queue for current state. The UI keeps a token in page memory and sends it only to the same origin. It never provides simulator controls.

1. Discover the approved depot aliases, regional installation, duty roster and evidence policy. Verify the operator-owned account-to-person mapping before enrollment. The synthetic manager fixture combines enrollment and security duties. A separate admin seat can hold enrollment instead. Enrollment cannot change the roster, grant policy or infrastructure.
2. As B manager, preview the profile. Review the fixed plain-text playbook, one-to-seven-day retention, region and both dry-run outcomes per alias. Remove unused aliases. Review the next revision and digest before enabling. Replaying the identical commit with its original revision returns the same result. Any intervening change requires another preview. A new revision invalidates previous pending actions. Do not edit history to rebase decisions.
3. As B source (dispatch analyst), paste the following CSV, replacing TIME with a recent ISO 8601 timestamp including Z or an offset. Use fresh seven-digit ticket numbers for new cases.

```csv
ticket,depot,time,gateway,carrier,driver
INC1000001,N01,TIME,fault,healthy,synthetic_1
INC1000002,S01,TIME,fault,outage,synthetic_2
```

4. Confirm immediate duty queue visibility. The first case proposes OPS-NORTH. The second stays on hold for investigation. Inspect the timestamp, depot, gateway, carrier, pinned playbook, revision, deadline, destination, operation and digest. Replaying the same normalized rows is safe. A conflicting ticket aborts the entire import.
5. As B reader (regional supervisor), review and approve the first assignment. As B manager (security duty officer), independently inspect the exact same proposal in the simulation and approve. Rejection before dispatch closes the proposal. A linked person cannot supply both votes. The deadline is at most 30 minutes from intake and never beyond evidence expiry.
6. Reload after the next ten-second worker cycle. Inspect both decisions, timeline and SIM receipt. A trusted auditor seat can inspect pseudonymous actor IDs. The worker deletes expired evidence during polling. Evidence becomes unavailable at its deadline even during worker downtime. Audit, decision and receipt metadata remain. A shorter retention setting tightens existing deadlines and extending it cannot restore deleted or expired data.
7. For manual states inspect installation, revision, roster, evidence, grant and receipt history. Never reset a case or resend an uncertain assignment. Reconciliation checks the same operation, destination and receipt. Escalate missing proof for manual investigation. Stop this project with the matching Compose command using `stop`.

## Reproduce acceptance

Use a **fresh disposable** test project. The regression fixture truncates test data. Never run it against a demonstration database. From a separate PowerShell session with existing ignored local inputs run

```powershell
$env:DB_NAME = "bridge_test"
$env:COMPOSE_PROJECT_NAME = "alder-checks"
docker compose build api
docker compose up --wait db
docker compose run --rm init
docker compose run --rm --no-deps test
docker compose run --rm --no-deps test python scripts/b1_demo.py
docker compose restart db
docker compose up --wait db
docker compose run --rm --no-deps test python scripts/b1_demo.py --resume
```

The first script starts with a valid grant, approves as supervisor, forces expiry, approves as security and simulates loss after one assignment. Resume requires an uncertain case without a published receipt, reconciles, verifies the same operation, checks exactly one renewal and one effect, and denies another send. [CI](../.github/workflows/ci.yml) also runs the [A1 recording lifecycle](phase3.md), prior-schema upgrades, empty downgrade and packaging checks. Schema 0009 refuses downgrade after activation. Restore an authorized regional backup into an isolated database and reconcile history before resuming any processing.

## Boundaries for review

For focused verification, run `docker compose run --rm --no-deps test pytest -q tests/test_alder.py` after test initialization in the disposable project above. The regional test creates and removes its own temporary PostgreSQL database. The CI browser step runs `python scripts/alder_browser.py --stale` before starting the simulator, then runs the original receipt walkthrough. Schema 0010 blocks downgrade when a deployment pin or stale history exists. Preserve a backup and use an isolated restore in that case.

No real ServiceNow or OAuth request, provider assurance, real-person identity verification, live customer data or production deployment. Confirm provider grant support, dedicated regional secrets and identity lifecycle, duty roster, regional terms, retention exceptions, audit and backup deletion before any real deployment. The local fixtures reuse development login settings across isolated test projects. Separate production credentials and a verified identity directory would be required. The profile permits a fixed playbook per revision, no free-form instructions. The queue is a small demonstration snapshot without paging or push updates. All Phase 4 limitations remain in force.
