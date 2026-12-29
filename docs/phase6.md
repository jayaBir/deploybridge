# Phase 6 · deferred AWS design and cost reference

**Status: local design and CI only. No provisioned AWS environment or published release.** The approved baseline is 33bfa4447cf6a948ab96d1ceae7efb6f8edea017. This inventory is retained for future planning. AWS provisioning, deployment and RDS recovery are deferred and unverified. The current [zero-expenditure scope](acceptance-criteria.md#phase-6-zero-expenditure-review) uses local containers and free standard CI runners only. It authorizes no expenditure, external delivery, credentials or live connector.

Read the [release, recovery, permissions and teardown runbook](phase6-runbook.md) before reviewing any request.

## Exact proposed inventory

|Profile|AWS region and network|API and worker|
|---|---|---|
|meadowline, shared|us-east-1, 10.61.0.0/20, us-east-1a and us-east-1b|Local-only API health probe and deterministic simulation worker using db_worker|
|alder, dedicated|eu-west-1, 10.62.0.0/20, eu-west-1a and eu-west-1b|Alder-only API and retention process using the pinned db_dispatch login. No assignment processing|

Use one approved account and separate encrypted, locked state per profile. Prefer a separate account for Alder. Never switch a populated state to another profile. No backend or credentials are checked in. Do not use local state for a real rollout. Provisioning a state backend also needs authorization. No route or resource is shared between profiles. AZ letters must be available in the selected account.

Each profile uses the following inventory.

- One VPC, two private /24 subnets (first two blocks), one private route table with two associations, three security groups (tasks, database, endpoints). No public IP, internet or NAT gateway, load balancer, bastion, peering or API ingress. TCP 5432 only from task SG to database SG. TCP 443 only to endpoint SG and the regional S3 prefix list. DNS uses the VPC resolver. This is a closed smoke environment. Client access, authenticated TLS ingress and DNS filtering require further review.
- Four PrivateLink services (ECR API, ECR Docker, Logs, Secrets Manager) across two AZs, eight billable endpoint interfaces, and one S3 gateway endpoint for image layers. [ECR endpoint requirements](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html).
- One immutable-tag private ECR repository with basic push scanning. One ECS cluster, three Linux x86-64 Fargate task definitions, two services with rollback circuit breakers. Each task has 0.25 vCPU, 512 MiB, default 20 GiB ephemeral storage, no ECS Exec, no capabilities and a read-only root. Desired counts default to zero. Reviewed activation permits one API and one worker. One ephemeral migration task. No live dispatcher, model, browser traffic or autoscaling.
- One private encrypted Single-AZ RDS PostgreSQL 16 db.t4g.micro, 20 GiB gp3, parameter and subnet groups, SSL enforced, seven-day automated recovery, deletion protection and final snapshot. Verify supported minor, [vector extension version](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html) and [TLS trust](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PostgreSQL.SSL.html) in each region before approval. PostgreSQL 16 compatibility is tested locally. RDS grants and provider availability remain unverified.
- One versioned SSE-S3 bucket with public access blocked, TLS required and destructive emptying disabled. Reserved for an approved archive, no application access or writes. Versioning retains prior data. Keep empty until retention and deletion rules are approved. Three seven-day log groups. No raw evidence, secrets, database dumps or request bodies in logs.
- Three task roles without application AWS grants and three execution roles. Each execution role has only ECR token retrieval (requires wildcard), read access to its repository, stream writes in its log group and GetSecretValue for its own password. Three empty password containers plus the RDS-managed master secret. No plaintext values in Terraform, task definitions or outputs. No master access for tasks. Rotation requires coordinated database rotation, task replacement and verification. Environment injection remains visible to the running process.

## Estimated costs before authorization

USD on-demand Linux rates, no free tier or credit assumed. Snapshot from the public AWS Price List regional offers retrieved 2026-12-29. For each region substitute its code in the public CSV path `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/SERVICE/current/REGION/index.csv`. Filter OnDemand, PostgreSQL Single-AZ instance hours and gp3, Linux x86 Fargate, VpcEndpoint-Hours, standard storage and first usage tier. Recheck before any spending. [AWS price list guide](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-the-aws-price-list-bulk-api.html).

|Unit or scenario|Northern Virginia|Ireland|
|---|---:|---:|
|[RDS](https://aws.amazon.com/rds/postgresql/pricing/) AmazonRDS instance / hour|0.016|0.017|
|gp3 / GB-month|0.115|0.127|
|[Interface endpoint](https://aws.amazon.com/privatelink/pricing/) AmazonVPC / AZ-hour|0.010|0.011|
|[Fargate](https://aws.amazon.com/fargate/pricing/) AmazonECS / vCPU-hour + GB-hour|0.04048 + 0.004445|0.04048 + 0.004445|
|[Secrets](https://aws.amazon.com/secrets-manager/pricing/) AWSSecretsManager / secret-month|0.40|0.40|
|[AmazonECR](https://aws.amazon.com/ecr/pricing/) + [AmazonS3](https://aws.amazon.com/s3/pricing/) / GB-month each|0.10 + 0.023|0.10 + 0.023|
|[Logs](https://aws.amazon.com/cloudwatch/pricing/) AmazonCloudWatch ingestion / GB|0.50|0.57|
|730-hour base with both services at one|92.12|98.93|
|Two-hour demonstration|0.32|0.34|
|Four-hour allowance|0.57|0.61|

Run `python scripts/costs.py`. Base includes eight endpoint AZ-hours each hour, both tasks, database, four secrets and 1 GB each ECR and S3. Short estimates prorate the base and add a 15-minute migration, 1 GB endpoint traffic at $0.01, 100 secret reads at $0.000005 each and 0.1 GB log ingestion. Combined two-hour estimate **about $0.66**, four hours **$1.18**. Combined base about $191.06/month. Endpoint hours alone cost $122.64/month across both. Zero replicas still leave chargeable resources.

These are planning estimates, not a spending ceiling. Allow for rounded partial endpoint hours, creation and deletion time, extra rollout tasks, cross-AZ traffic, CPU credits, log retention, requests, image scanning settings, extra backups, manual snapshots, archived versions, billing delays, state storage and tax. No data export, internet gateway, public IPv4, custom KMS keys, paid registry tier or enhanced scanning assumed. Residual storage can continue indefinitely until removed.

**If cloud work is reconsidered**, refresh prices first and obtain separate approval for a specific account, profile, region, approved digest, deployment window, named teardown operator and maximum budget. Prefer one profile first. Suggest a two-hour timer and $2 per-profile review threshold. Confirm cost alerts before launch, check at 30 and 90 minutes, stop immediately on unexpected usage and start cleanup before the deadline. An alert cannot cap AWS charges. No budget or paid service has been created.
