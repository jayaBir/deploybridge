# Evaluation protocol

All figures below are proposed pilot gates. No baseline, benchmark or deployment has been measured.

Create a synthetic corpus with versioned runbooks, distractors, conflicting revisions and labeled event windows. Use 40 development and 80 held-out incidents balanced across customers, including at least 20 insufficient-evidence or failure cases. Split by incident family to avoid paraphrase leakage. Two reviewers independently label relevant spans, severity, destination, permissible tools and required decisions, then adjudicate disagreements. Version the corpus manifest, labels and license provenance. Freeze the test split before tuning.

|Measure|Definition and proposed gate|
|---|---|
|Retrieval|At K=5, macro recall ≥0.85 and precision ≥0.40 across answerable incidents. MRR of first relevant hit ≥0.75. Mean reviewer relevance of returned passages ≥1.4 on a 0–2 scale. Report by source and tenant.|
|Grounding|≥95% of factual claims supported by cited evidence; ≥98% of citations resolve to the correct supporting revision/span. Abstain on ≥90% of unanswerable cases.|
|Agent|Correct terminal outcome ≥90%; permitted and appropriate tool selections ≥95%; first-pass schema validity ≥98%. Zero unauthorized writes, 100% approval compliance and 100% expected safe terminal or recoverable states in injected failures.|
|Service|Proposed p95 durable ingress ≤500 ms at 10 requests/s for 15 minutes; <1% unexpected 5xx. Target 99.5% monthly availability from synthetic probes. CPU and memory p95 <75% of allocated resources during load test.|
|Model budget|Record input/output tokens and retries per run; proposed p95 ≤12,000 total tokens and mean model+embedding spend ≤USD 0.25 per completed investigation. Report failed-run spend in numerator and price snapshot separately.|
|Customer outcomes|A median time from receipt to review-ready <10 min and ≥25% lower active analyst minutes than manual. Both customers ≥90% incident classification accuracy, B ≥90% correct escalation destination, material human correction on ≤15% of summaries.|

Compare lexical-only against hybrid retrieval with identical evidence filters; test reranking as a separate ablation. For human outcomes use matched manual and assisted case families, counterbalance order and capture active work separately from queue/approval waits. Publish raw numerator/denominator, missing labels, bootstrap intervals and per-tenant distributions. Compare small strata descriptively. Retain model/config/prompt/index revisions, seed, sampling settings, hardware, token price assumptions and commit ID. Repeat stochastic runs three times. Replay deterministic connector fixtures and inject provider outage, invalid output, crashes and ambiguous receipts. Run live provider measurements only with separate authorization. A local trial cannot establish monthly availability.

## Evidence classes and dataset custody

Begin with eight synthetic Meadowline development incidents drawn from the planned 40 development cases: two grounded answers, two missing-evidence cases, one misleading runbook, one duplicate delivery, one reviewer rejection and one ambiguous receipt. Use them to develop the single-ticket slice. Expand coverage after that slice works. An evaluation owner seals the separate 80-case held-out corpus, labels, splits and content digests in an immutable versioned manifest before tuning. Restrict label access, verify digests before scoring and publish corrections under a new version with a change log. Never tune on held-out failures and then report the same split as fresh evidence.

|Evidence class|Permitted inference|
|---|---|
|Deterministic functional|Fixture models and recording adapters verify contracts, transitions and approval behavior.|
|Retrieval quality|Run pinned real embedding and lexical/hybrid indexes against human evidence labels. Fixture vectors only test plumbing.|
|Actual model and agent quality|Score real model generations and tool choices on the sealed corpus, identify model and policy revisions and report stochastic variation.|
|Reliability and security|Real PostgreSQL roles, concurrent workers, fault injection and negative tests establish observed isolation and recovery behavior.|
|Simulated business outcomes|Timed matched exercises with human reviewers estimate pilot outcomes. Label simulations explicitly and report sample sizes.|
