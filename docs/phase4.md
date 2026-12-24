# Meadowline A1 · JSM Cloud sandbox operator guide

**The owner accepted [all nine gates](acceptance-criteria.md#phase-4-single-operator-acceptance) for one single-operator portfolio demonstration.** The [execution record](phase4-evidence.md) separates deterministic investigation generation, genuine Jira API results and owner-operated visibility checks. The standard A1 stack still uses the [recording adapter](phase3.md). No Jira credentials, permit, site or outbound sandbox step are configured in Compose or GitHub Actions.

## Closed demonstration and future runs

The owner manually used the distinct duty-lead principal. The same person inspected the agent and customer views in separate sessions. This verified the behavior of those roles without demonstrating independent human separation of duties. Jira project isolation could not be verified. The owner accepted that risk and the unavailable numerical future bill estimate only for this personal synthetic sandbox.

The single-use process exited, its in-memory permit ended and the runner stopped. The owner revoked the write credential and retained the original read-only credential. No authorization carries forward. Never replay the completed operation. Any new run requires fresh readiness checks and action-specific consent. The checklist below describes the normal prerequisites. The demonstration exceptions do not waive them for another run.

## Read-only readiness checklist

Stop if any check is unknown. Do not create a site, start a trial, invite a paid agent, issue credentials, post a comment or change device controls during verification.

1. Obtain owner authorization for read-only verification on a named personal Jira Service Management Cloud site. Record the site URL and verified cloud UUID from site administration. Verify the Free plan, available agent allocation, zero incremental billing, device and network permission, synthetic-only project and absence of customer or employer data. Reject any automatic trial or paid dependency.
2. Identify one existing synthetic request by numeric issue ID and current issue key. Confirm no forwarding, automations or notification paths to third parties. Confirm a separate duty lead and an independent agent viewer. Use a dedicated integration agent restricted to that project with browse, request read, internal comment read and add-comment permission. A customer-only identity is unsuitable. If the plan cannot enforce isolation, stop.
3. Inspect administrator records for the agent account ID, scoped token owner, expiry, revocation and project grants. Use the [scoped-token gateway](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/). Check the [request REST reference](https://developer.atlassian.com/cloud/jira/service-desk/rest/api-group-request/) against the scopes actually offered. Candidate granular permissions are read:request:jira-service-management, read:request.comment:jira-service-management and read:user:jira. Only the eventual write identity needs write:request.comment:jira-service-management. Verify availability and effective permissions separately. Do not substitute broad credentials.
4. With separate read permission use authenticated GET only at https://api.atlassian.com/ex/jira/{cloudId}/rest/servicedeskapi/request/{issueId}. Match issueId and issueKey. Read /comment pages and /comment/{commentId} relative to that request. Check a known synthetic internal example has boolean public=false, stable ID, complete body and author.accountId. Compare with an independent agent view and a customer view that cannot see it. Check an existing synthetic operation marker if available. Missing examples leave verification pending. Never follow provider links or print returned text, tokens or headers.
5. Record only sanitized checks and unresolved items. **Stop here.** Read access never authorizes a write.

## Separate approval required for one action

Before enabling dispatch obtain recorded owner consent for the exact site and cloud UUID, project, request ID and key, integration account ID, credential reference and scopes, expiry, independent reviewer, tenant, proposal version and digest, exact synthetic comment including operation marker, internal visibility and test window. Require a separate authorized lead decision on that same proposal. Use no script impersonating the reviewer. If the proposal expires or changes, repeat authorization. Never share secrets in an approval request.

### Provisioning contract for an authorized operator

* Use a dedicated isolated database, no mixed queues. Back up before Alembic upgrade from 0007. Only the provisioning administrator sets all four bridge.targets columns for the Meadowline checkout tenant together. Use cloud (UUID), issue (decimal string), ticket (project key and number), account (agent account ID). All null retains local recording. MEADOW-1 remains the logical checkout alias. Inspect the actual jsm object before approving. Existing schema-1 proposals cannot become external sends.
* Configure the API process alone with MEADOWLINE_TENANT, MEADOWLINE_SOURCE_TOKEN for its registered relay and a distinct random MEADOWLINE_RELAY_KEY of at least 32 bytes from a secure process launcher. Keep the API on loopback or protected TLS. Use the [signed webhook contract](api-contracts.md#signed-meadowline-relay). Run the worker in a1 mode. The sandbox uses only synthetic redacted inputs. Keep all credentials outside fixtures, alerts and uploaded evidence.
* The dispatcher alone receives DISPATCH_URL and two file references via JSM_PERMIT_FILE and JSM_CREDENTIAL_FILE. Mount separate owner-controlled, read-only JSON files outside the repository, build context and artifacts. The permit contains tenant, operation, digest and target copied from action.jsm. The credential contains that same target, email, token, expires (integer UTC Unix seconds) and revoked (boolean). Match the agent to its token in trusted administration before provisioning. Before the first POST, the dispatcher calls [Get current user](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-myself/#api-rest-api-3-myself-get) using GET /ex/jira/{cloudId}/rest/api/3/myself on the same gateway. The documented granular scopes are read:user:jira (already required), read:application-role:jira, read:group:jira and read:avatar:jira. Confirm those read grants with the owner before provisioning. Stop if unavailable. Do not widen to administrative permissions. Rotate or revoke at Atlassian and replace the file atomically. Remove the permit and drain workers before changing destinations. An in-flight request cannot be recalled.
* Withhold the permit until approval. The dispatcher reloads it each iteration. It reads the credential before each call. The identity response must have active=true and the exact approved accountId. A missing or mismatched identity prevents the send fence. A transient identity lookup failure permits only bounded preflight retries. After the fence, expiry, revocation or a changed authorization header stops the POST and leaves the operation isolated. Only the verified header is sent. No identity response is persisted. Reconciliation remains read-only. Never enable HTTP debugging, wire capture or request-body tracing. Missing permission or configuration leaves the integration unverified. Default services never require Jira secrets.

## Failure handling and evidence

|Event|Durable outcome|
|---|---|
|Denied, stale, expired or rejected decision|No POST. A second authority check after request lookup catches intervening changes.|
|Invalid credential or 401/403|Manual review. Verify revocation and account privileges out of band.|
|Read timeout, server failure or 429|Bounded retry, four claims total, exponential delay with numeric Retry-After as a floor. Delays beyond one hour or malformed values require intervention.|
|POST timeout, lost 201, crash, POST 429|Only reconciliation can follow the committed send fence. Preserve the same operation even if no bytes were sent.|
|Multiple, missing, altered, public or unverifiable matching comments|No receipt. Isolate for manual resolution. Check the approved request and its history independently. Never reset or replay the operation.|
|Confirmed|An exact unique marker match and direct comment GET yield jsm/{commentId}. The proposal supplies the cloud and request. This application check alone cannot close the sandbox gate.|

A claim lasts 90 seconds. Each HTTPS call uses a six-second socket timeout and a 512 KiB response bound. Reconciliation scans at most six pages of 50 comments including both visibility classes. Clock skew, pagination changes, provider normalization, incomplete visibility and delayed indexing can force manual review. Never infer absence from an incomplete scan. A stale worker cannot commit a receipt or claim another POST. No atomic commit spans PostgreSQL and Jira. Separate owner verification must check a single internal comment, exact approved content, author, operation, ID, duplicate delivery suppression and customer invisibility. Store sanitized evidence only.

Migration 0008 adds the dispatch fence and target metadata. Downgrade to 0007 is allowed only with no JSM proposals. After any such proposal, stop workers and preserve the operation ledger. Recover forward or restore a trusted backup offline and reconcile every possible external effect before restarting. Never restore a prior send capability without accounting for later writes.

## Offline reproduction

Use the disposable bridge_test environment in the [A1 operator guide](phase3.md). Run Alembic upgrade head, downgrade 0007 and upgrade head again before testing. Run pytest tests/test_jsm.py followed by the complete pytest suite. The tests replace the HTTPS connection with controlled responses and run real PostgreSQL roles. The hosted foundations workflow covers Windows unit tests, Linux migration and regression checks, dependency and secret scanning, wheel import and all three Compose restart scenarios. No live provider job is required or authorized here.

### Development evidence before the identity correction

On Windows with Docker Desktop, an isolated Compose bridge_test database and the CPython 3.12 test image, `alembic upgrade head`, `alembic downgrade 0007` and `alembic upgrade head` succeeded. Strict mypy checked 15 modules. `pytest -q --tb=short -p no:cacheprovider` passed all 113 cases, including 23 webhook and simulated JSM cases. Local Ruff formatting and lint passed. These are offline results. Consult the PR for hosted checks.

The [reviewed implementation CI](https://github.com/jayaBir/deploybridge/actions/runs/51589051165) subsequently passed 119 tests on Linux, including six additional identity checks, and 28 Windows unit tests. Neither job posts to Jira.
