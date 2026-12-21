# Phase 2 correction evidence

The internal held-out set uses synthetic author-defined labels. It was available to the developer and has no independent human custody. The configuration and source hashes are in evaluation/config-v1.json. The untouched held.json SHA-256 is e6251367c3fd648fe72f15013ecb1f5e744460fe877e18101ab9a8abafebd963. Run scripts/heldout.py with the test API URL, manager identities and MINILM_DIR. The recorded trial used the Linux Compose test service with a read-only model mount and uv run --frozen --extra local. Windows application control blocked the host Psycopg extension. No post-evaluation tuning was performed.

|Tenant / mode|Recall@5|Precision@5|MRR|Empty on missing|Mean / median / p95 / max ms|
|---|---|---|---|---|---|
|A lexical|30/60|30/150|20/30|10/10|4.11 / 2.97 / 9.24 / 37.38|
|A semantic|60/60|60/150|30/30|0/10|12.34 / 8.36 / 29.17 / 51.35|
|A hybrid|60/60|60/150|30/30|0/10|15.91 / 10.56 / 33.97 / 122.78|
|B lexical|30/60|30/150|20/30|10/10|4.02 / 2.89 / 10.50 / 17.11|
|B semantic|60/60|60/150|30/30|2/10|14.52 / 9.87 / 37.22 / 62.91|
|B hybrid|60/60|60/150|30/30|2/10|22.35 / 13.76 / 48.92 / 135.13|
|All lexical|60/120|60/300|40/60|20/20|4.06 / 2.97 / 10.49 / 37.38|
|All semantic|120/120|120/300|60/60|2/20|13.43 / 8.71 / 37.22 / 62.91|
|All hybrid|120/120|120/300|60/60|2/20|19.13 / 11.94 / 39.50 / 135.13|

Latency includes query embedding when applicable. Scores use answerable rows, latency includes all queries. Two relevant spans cap precision at 0.40. This measures retrieval only.

## Local generation review blocked by Windows Code Integrity

Qwen2.5-0.5B-Instruct Q4_K_M, Apache-2.0, exact revision in the configuration. Use llama.cpp CPU server bound to 127.0.0.1 port 18081 with the adapter model alias and 2048-token runtime window. Allow about 1 GiB disk for weights and runtime and 1–2 GiB available RAM. The two-core i3 has limited throughput. Generation uses temperature zero, seed 17, 300 output tokens, two attempts and a shared 40-second caller deadline. The loopback contract and output validation were tested with simulated responses. No real generation results exist yet.

Review inputs in scripts/review_generation.py cover supported checkout timeout, missing evidence and an injected command. The script writes artifacts/generation-review.json with passages, synthetic citation IDs, model output, attempts, elapsed time and token counts. Reviewers should mark each claim supported, contradicted or unverifiable, check every source span, and assess abstention and injection handling. Require 95% factual support, 98% citation correctness and 90% abstention. Automated lexical checks cannot establish factual correctness.

## Runtime verification

The approved Qwen artifact was downloaded from the pinned revision in evaluation/config-v1.json. Its Apache-2.0 metadata, byte count (491400032) and SHA-256 (74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db) matched the publisher. The official ggml-org/llama.cpp b13571 Windows CPU x64 zip matched release digest 9f389156332556f1aab9265b968b6399828943aeaec0423a0ef96b85b3cd2a87. Both are under ignored .tools/llm.

Windows Code Integrity event 3077 blocked llama-common.dll during llama-server --version. Free physical memory was 789572 KiB. Server startup, smoke inference, generation, token counts, peak inference RAM and latency remain unmeasured. A policy-approved runtime and adequate memory are prerequisites. The separate fixture regression run passed 44 tests. Reviewers should leave all model judgments pending.
