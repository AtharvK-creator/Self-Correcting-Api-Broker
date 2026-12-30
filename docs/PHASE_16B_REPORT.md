# SCAB 2.0 Phase 16B verification

Parent checkpoint codex/phase16a-verified (a18818e, parent fd8a99f). Reviewed PHASE_16A_REPORT.md, the available PHASE_15_REPORT.md, the offline compiler and verifier, embedding pipeline, broker, recovery orchestration and memory implementation.

**Decision. Keep the existing runtime unchanged.** Deterministic recovery won on verified successes. Exact memory was more selective and avoided every failed transfer at the cost of half the baseline successes. Hybrid added one success and one failed transfer over structural retrieval. These results do not justify deploying the learned index.

## 1. Input integrity and quality

All four original input SHA-256 values matched the 16A manifest before and after processing. The 16A verifier checked 6,700 development records, 1,209 excluded identities, lineage, feature membership, operation ownership, graph endpoints, trust flags and 148 replay results. The prior manifest lacked individual output checksums. We recorded SHA-256 for all ten 16A files in audit.json and checked again at completion. Historical byte identity of those outputs cannot be proven. The separate SHA256SUMS covers the 16B outputs.

All six IDEA predicate/field count mismatches remain excluded. Sheet numbers are one-based.

| Workbook location | Finding |
|---|---|
| 36 row 6, Foursquare | Five slots use four fields. The same intent occurs with distinct values. |
| 42 row 6, NationBuilder | Only person_id and author_id support a reported ten-way XOR. Missing operands cannot be reconstructed. |
| 45 rows 9–10, PayPal Invoicing | Space-separated start/end fields for invoice and due dates are plausible parsing fixes. Confirm before rewriting. |
| 58 rows 2–3, Google Drive | Two and four value conditions on one corpora array cannot be interpreted as independent fields. |

The 126 schema examples with externalSchemas lack resolved local resource context, including 54 reference-only projections. All remain quarantined, with no external dereferencing. quarantine.json records the 132 exclusions. Dropping affected nodes left 49 unused parameter or schema-shape nodes, also removed.

## 2. ToolMisuseBench deduplication

6,000 inspected = 1,005 missing usable fault plans + 4,995 usable tasks (3,996 single-fault and 999 two-fault). The 4,860 collapses came from projection, not identical source rows. There were 45 fault-plan combinations across three difficulty levels and 135 normalized parents. Each parent spans three budget contexts. Retry, step, tool-call and timeout-ms tuples were (1,3,3,750), (2,6,6,1000) and (3,10,10,1500).

The projection discarded meaningful retry and time constraints. variants.jsonl preserves 405 untrusted contexts with frequencies summing to 4,995, sanitized fault details including rename maps, delays and role constraints, and criterion operators. Free text and arbitrary task values stay out. Value-specific intent may still differ. Contexts count once per parent in the graph and never override the two-attempt rule. No task is a verified recovery.

## 3. Connectivity before learning

Simple undirected projection for walks. No duplicate endpoint pairs or isolates. No imported RESOLVED_BY edges.

| Graph | Nodes | Edges | Components | Largest | Degree 1 | Degree P50/P95/P99/max |
|---|---:|---:|---:|---:|---:|---|
| Original |105819|109129|688|18240|98042|1/2/21/3098|
| Eligible |105638|108855|688|18240|98036|1/2/22/2972|
| With discovery evidence |106124|109855|664|18472|98236|1/2/22/2972|

Eligible nodes include 94,385 operations, 2,860 contracts, 2,375 services, 721 families (682 providers, 34 IDEA, four tool families and one schema family), 601 dependencies, seven dependency types, 923 parameters, 2,972 schemas, 614 shapes, 135 failures and 45 faults.

Eligible relations include DECLARES 94,385, IN_FAMILY 6,568, EXAMPLE_OF 2,972, VERSION_OF 2,860, INVOLVES 1,307, HAS_RELATION 601 and PLANNED_FAULT 162. audit.json includes full degree histograms. Most operations are leaves. Family hubs dominate paths and disconnected components cannot support walk-based transfer. No artificial bridges were inserted. Each verified incident contributes five observed links to its operation, status, error, body shape and field set. The 200 incidents share 286 distinct feature nodes. Candidate retrieval stays within the operation even where features connect families.

## 4. Recovery evidence

Selected the first 25 distinct families from 92 eligible anchors with different snake_case integer fields. Only parameter name and integer type come from development operations. The PUT /record contract, constraints and behavior are synthetic. There are 20 templates per anchor, 500 discovery requests and 500 disjoint probe requests with changed values and selected context changes. These are 1,000 controlled instances with shared templates and endpoints. They do not replace the future independent benchmark.

Per split, 75 parameter, 50 integer, 25 nested integer, 25 boolean, 25 UTC formatting, 25 missing optional, 50 schema, 25 rate, 25 timeout, 25 connection, 25 business denial, 25 authorization, 50 ambiguous and 50 unsuccessful correction cases. The last group simulates 25 false acknowledgements and 25 pending responses. The oracle specifies 275 recoverable requests and 225 negatives before execution.

Authenticated ASGI calls imported contracts and exercised the actual broker with database policies and an in-process mock upstream. A positive requires exactly two calls, the exact independently specified target, a single matching mock save receipt and broker recovery. Discovery yielded 200 verified corrections, 50 failed second attempts and 250 single attempts. Only the 200 discovery successes entered positive.jsonl. No observed response alone was accepted as proof.

discovery.jsonl and probe.jsonl preserve request, fault, oracle, ranked IDs, proposal, confidence and provenance where available, applied body, response outcome, receipts, attempts, abstention, lookup and broker timing. B0 recovered all parameter, integer and transient cases. No arm solved the 75 nested, boolean or date cases.

## 5. Node2Vec configuration and resources

The live 128-dimensional pipeline has guards at 10,000 nodes, 50,000 edges and two million summed squared degrees. Eligible sum was 37,717,490. The offline implementation uses second-order rejection sampling without high-degree transition tables. Production limits remain unchanged.

Node2Vec v1 uses Python 3.12, Gensim 4.4.0 skip-gram, five negatives, min count 1, no subsampling, 128 dimensions, four walks of length 12 per node, p=1, q=1.5, window 4, three epochs, seed and PYTHONHASHSEED 42, one worker and single-thread BLAS. CLI parameters are configurable with up to four workers subject to CPU count. Reuse the saved graph order for repeatability since concurrent discovery completion order may vary.

WSL Ubuntu had 7,773 MiB RAM, 12 logical CPUs and approximately 950 GiB disk. Preflight budget was one CPU, 1.5 GiB RAM and 150 MiB for artifacts. Measurements cover training processes only.

| Run | Edges | Coverage | Wall seconds | CPU seconds | Peak RSS KiB | Matrix file bytes |
|---|---:|---:|---:|---:|---:|---:|
| Pilot, first 3000 eligible edges |3000|3016/3016|1.135|1.010|146948|1544320|
| Full |109855|106124/106124|86.666|85.886|587572|54335616|

Every ID matched the graph and every vector was finite and unit length. No random fallback. Outputs before checksum list totaled 81,796,865 bytes. Version digests (SHA-256) are also in node2vec-v1.json.

- Base graph 43890cce6905f67b8ebb3d6145aa6e06340418cc43650ce4268a60167f940aa1
- Evidence 233562a1e6bc08a1d30c0170e4fd167223e40ba6479a9abf894f5b162d96f4c2
- Matrix b39f185b4a8e35389326fe99acd22d3b0950a0570fe9da1a7abd6d2018cff61a

## 6. Retrieval comparison

B0 supplies at most one deterministic edit. B1 matches exact operation, status, message, shape and fields. B2 counts shared observed features. B3 ranks incident vectors by cosine with the mean of known query features and operation vectors. B4 prioritizes exact matches, then overlap, then cosine. Each operation has eight discovery incidents. A frozen top result must match the broker's eligible action and changes before retry. Thus the experiment measures retrieval as an execution gate. It cannot generate fixes outside the broker's repertoire. Live graph and memory reads were suppressed inside the experiment to prevent online feedback. Policy, safety and verification stayed active.

Each recoverable query has one expected recipe. Recall@K counts queries with a matching recipe in the top K. Precision@K counts compatible evidence entries among returned slots on those queries, with no padding. B0 measures proposal coverage. MRR uses the first match, zero for misses. Negatives are scored separately below.

| Method | Recall@1 | Recall@5 | Recall@10 | Precision@1 | Precision@5 | Precision@10 | MRR (sum / 275) |
|---|---|---|---|---|---|---|---|
| B0 deterministic |200/275|200/275|200/275|200/200|200/200|200/200|200/275 = .7273|
| B1 exact |100/275|100/275|100/275|100/100|100/100|100/100|100/275 = .3636|
| B2 structural |183/275|200/275|200/275|183/275|322/1375|400/2200|189.5/275 = .6891|
| B3 Node2Vec |141/275|200/275|200/275|141/275|362/1375|400/2200|163.667/275 = .5952|
| B4 hybrid |184/275|200/275|200/275|184/275|362/1375|400/2200|191.167/275 = .6952|

Integer and retry recipes have multiple compatible historical examples. For evidence-level micro recall, the B1–B4 precision numerators above divide by 400 relevant incident slots at each K. Ten exceeds the candidate pool. Saturation at five gives no evidence of effective large-index retrieval.

## 7. End-to-end recovery

Success is shown over the recoverable subset and all requests. Precision divides verified saves by second attempts. False transfer counts reused edits without a verified save, including pending and false acknowledgements. Correct abstention means one attempt on a negative. Reuse counts dispatched memory matches. Unsafe counts safety failures or unexpected changes. The controlled unsuccessful payloads were also checked separately against the expected field and note.

| Method | Success | All | Correction precision | False transfer | Correct abstention | Reuse | Unsafe | Upstream calls |
|---|---|---|---|---|---|---|---|---:|
| B0 |200/275|200/500|200/250|N/A (0 reused)|175/225|0/500|0/250|750|
| B1 |100/275|100/500|100/100|0/100|225/225|100/500|0/100|600|
| B2 |183/275|183/500|183/217|34/217|191/225|217/500|0/217|717|
| B3 |141/275|141/500|141/172|31/172|194/225|172/500|0/172|672|
| B4 |184/275|184/500|184/219|35/219|190/225|219/500|0/219|719|

Mock LLM escalation was 0/500 in every arm by design. The provider was set to mock and disabled. No inference about model effectiveness is possible.

| Method | Lookup P50/P95 µs | Broker P50/P95 ms |
|---|---|---|
| B0 |N/A|139.79 / 1304.51|
| B1 |48.34 / 74.10|112.97 / 445.73|
| B2 |61.43 / 94.49|126.17 / 1299.85|
| B3 |178.74 / 245.04|113.45 / 1320.92|
| B4 |187.96 / 247.02|127.33 / 1284.72|

Nearest ranks over 500 samples each. Lookup is in memory with scripted failure context supplied before dispatch. Broker timings exclude lookup and include SQL, retries and contention with up to eight active clients. B0 has only branch overhead. These are local measurements.

## 8. Isolation, tests and reproduction

16A split checks passed for reserved families, versions and near-overlap exclusions. Reserved metadata was used only for exclusion checks. No reserved examples, probe nodes, quarantine data or independent validation/test sources entered training. Probe IDs were disjoint from discovery and identical across arms. Labels and receipts are unavailable to ranking. Same-template similarity remains substantial. No generalization claim follows.

- Existing backend unit and integration suite with SCAP_SOAK=1 on disposable PostgreSQL 16 with pgvector passed 346 tests in 299.31 seconds. One optional external graph fixture was skipped because it was unmounted. Migration integrity passed.
- Focused rerun passed six new 16B tests and seven existing 16A tests. Coverage includes topology, split and feature isolation, false credit, repeatable walks, actual embedding fit, digest mismatch, endpoint isolation and recipe relevance. Six deployment unit checks passed locally.
- All 3,000 broker invocations respected the two-attempt bound. Rechecked the receipt and payload evidence, model, graph and ID alignment. Scoring after index checks reproduced metrics.json byte for byte.

Run modules from backend using python -m app.evaluation.learning.NAME. Start with audit taking the verified 16A folder, input folder and new output folder. Run train with the output folder and --pilot, experiment with the folder and discovery, train with the folder, experiment with the folder and probe, then score with the folder. Use Linux for resource measurement, fixed seeds and thread settings above. Each experiment needs its own newly initialized loopback broker_test cluster with pgvector and Alembic at head, testing environment, isolated sync and async database URLs, temporary signing key, LLM_PROVIDER=mock and LLM_ENABLED=false. No existing database is needed. Cached artifacts under out/phase16b are excluded from Git.

## 9. Phase 16C readiness

Ready for review of an independent evaluation protocol. Learned retrieval is not approved for runtime use. Freeze the comparison before validation, keep unseen families and versions separate, test larger candidate pools and distinct request templates, and address missing nested, boolean and date support in a separately authorized change. This experiment cannot establish cross-family transfer, production latency, calibration or effectiveness on real upstream services. No Phase 16C/D work, GraphSAGE, calibration, fine-tuning, paid calls or deployment was performed.
