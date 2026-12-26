# Meadowline A1 · Sanitized integration evidence

The owner accepted this single-operator portfolio demonstration on [implementation 6947a1f](https://github.com/jayaBir/deploybridge/commit/6947a1fe8b9868152f7e323825bc80dfddbe6ad4). The run took place on 24 December 2026 in a personal Jira Service Management Cloud sandbox. Times below are UTC. The operation and receipt identify the synthetic test. Site, cloud and account identifiers, credentials, provider payloads and screenshots are omitted.

## Local investigation and manual decision

Two signed deliveries of the same synthetic checkout timeout returned 202 and 200 with identical incident and job IDs. PostgreSQL recorded one acceptance, one duplicate and one job. The worker used deterministic hash embeddings and the extractive fixture. The log recorded a checkout timeout. The runbook suggested connection exhaustion as a possible cause. The proposal cited both passages. This run did not exercise live LLM inference or establish the cause of an actual outage.

The owner authorized one internal comment, reviewed the exact text and citations in a local console and manually confirmed the decision under a distinct duty-lead principal. The decision bound version 1 to the stored digest. A single-use runner used the reviewed connector with a transport guard limiting the action to one exact POST.

|Field|Recorded value|
|---|---|
|Synthetic request|OPS-1|
|Operation UUID| `fa1bb418-6e8f-4767-83ac-5515e957c1e9` |
|Proposal SHA-256| `1be861dd165235ac67555fe599d38caaf70a03b1f913f36e2b2323f662c5bf87` |
|Remote receipt| `jsm/10001` |
|Proposal expiry|18:24:36|

## Genuine Jira execution and recovery

|Time|Observation|
|---|---|
|17:54:36|The workflow paused for review.|
|17:59:10|The duty-lead decision was recorded.|
|18:01:03|The workflow entered uncertain with a durable remote intent. The dispatcher revalidated authority and committed the send fence before sending.|
|18:01:09|The workflow completed with a confirmed receipt after remote read-back.|
|18:01:43|The isolated PostgreSQL database restarted with dispatch off.|
|18:01:58|The decision digest still matched the recomputed proposal fingerprint. One operation and one confirmed receipt remained, with no pending send or eligible reconciliation.|

The write credential passed active identity and target checks before dispatch. The execution session made nine GETs returning 200 and one POST returning 201. The operation marker was absent before dispatch and appeared exactly once afterward. The list lookup and a separate GET by ID confirmed the exact approved body, marker, expected author and boolean `public=false`. The original note 10000 retained its ID, author, body and internal visibility.

The database recorded epoch 1 and a committed send fence. No second POST was attempted. Controlled HTTP tests cover timeouts, lost responses, rate limits and crashes. The successful live run does not establish provider-wide exactly-once delivery.

## Owner verification and cleanup

- In the agent view the owner saw the original note and exactly one new integration comment with the expected author, content, marker and internal lock indicator.
- In a separate Incognito session the owner signed in as a customer, opened OPS-1 and confirmed both internal notes were invisible. The same operator performed both checks. API read-back was a separate machine check.
- The runner stopped and its in-memory permit ended. The owner confirmed revocation of the write credential, preservation of the original read-only credential, continued Free status and one agent. The numerical future bill estimate remained unavailable.

## Limits

Permission Helper failed, leaving provider-level project isolation unverified. The owner accepted this risk for this synthetic demonstration only. Independent human review, production credential management, production reliability, model quality and future costs remain outside this evidence. No permission to repeat the action remains.

See the [acceptance matrix](acceptance-criteria.md#phase-4-single-operator-acceptance) and [operating limits](phase4.md).
