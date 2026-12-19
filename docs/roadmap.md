# Delivery roadmap

Each gate requires owner review of the listed evidence. Dependencies refer to accepted prior phases. Timeline estimates require staffing, sandbox access, regional constraints and corpus size to be confirmed.

|Phase and dependency|Objective, scope and deliverable|Test, security gate and demonstration evidence|Non-goal|
|---|---|---|---|
|0 · discovery, none|Agree on two simulated customers, requirements, diagrams, contracts, ADRs and gates|Inspect remote and working tree; review links, isolation and approval paths. Present design for approval.|Runtime code|
|1 · foundations, 0 approved|Typed API, authentication, tenant context, incident persistence and migrations|Pytest contract and DB isolation tests, clean install and upgrade; replay an event and show one durable incident.|Model calls|
|2 · retrieval, 1|Ingest one service's synthetic logs and runbook, embed chunks, apply ACLs, return cited findings; evaluate optional reranking|Show ingestion rejection, citation resolution, held-out scores and lexical baseline.|Autonomous actions|
|3 · orchestration, 2|Build A's complete local vertical slice with LangGraph checkpoints, read tools, schema validation, review and a recording ticket adapter|Interrupt before approval, resume, reject or approve; inspect audit and prove zero premature writes.|Live mutation|
|4 · integrations, 3|Implement connector contract, signed webhooks and one genuine ticket sandbox integration; exercise credentials, budgets and reconciliation|Show a sanitized real receipt after approval, duplicate suppression, expired credentials and ambiguous timeout. Obtain sandbox access first.|Production ticket changes|
|5 · customization, 4|Add B's adapter and regional profile, two-person policy, dashboard, config preview and onboarding|Run A1/B1, negative cross-tenant tests, role-specific UI and onboarding replay. Label simulated vs genuine adapters.|General workflow builder|
|6 · deployment, 5|Docker images, Compose, CI, Terraform, reproducible tagged release and separately authorized AWS environment|Show clean rebuild, restricted IAM, migration, restore and rollback; provide deployment evidence and cost review.|Kubernetes or unauthorized spend|
|7 · reliability, 6|Instrument traces, metrics, cost and quality dashboard; load, security and failure exercises|Publish measured gate results, denial matrix and recovery traces, record unmet SLOs and exceptions.|Invented availability history|
|8 · handover, 7|Demonstrate both simulated deployments, discovery-to-requirement mapping, live policy change, troubleshooting and runbooks|Customer walkthrough, change/reapproval trace, matched business evaluation, operator recovery and handover sign-off.|Claims of real customer impact|

The first usable loop is one incident → citations → review → recorded action. Broaden formats, customers and infrastructure only after that loop is demonstrable. Complexity is moderate for foundations and UI, high for retrieval evaluation and regional isolation, and highest for reliable external dispatch across crashes. External sandbox availability and human labeling capacity govern the critical path.
