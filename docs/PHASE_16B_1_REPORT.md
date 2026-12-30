# SCAB 2.0 Phase 16B.1 — Recovery intelligence

Local development verification against codex/phase16b-verified, b31fa44. Reviewed the Phase 16B report, metrics, graph artifacts, training, retrieval, contract, ranking, dispatch and verification paths. The original SHA256SUMS passed before experiments and during rescoring. No original benchmark rows, weights or checkpoints were replaced.

**Decision. Retain the existing default selection strategy.** Safe contract handling closed the controlled capability gap. B5 matched the expanded deterministic engine on every execution outcome, with additional retrieval overhead and 450 mock escalations. The study provides no evidence that B5 improves on expanded B0.

## 1. Root causes and paired diagnosis

The original 500 requests consist of 275 recoverable cases and 225 negatives. All 75 B0 misses had no candidate. They split exactly into 25 nested integers, 25 boolean strings and 25 UTC timestamp strings. Integer conversion inspected top-level fields only, booleans lacked a strict parser, and schema string validation checked length without interpreting timestamps. The previous memory gate also required the highest ranked historical action and edits to equal an eligible broker proposal. A weak match could veto a valid repair.

| Original run | Parameter /75 | Integer /50 | Nested, bool, UTC /75 | Rate /25 | Timeout /25 | Connection /25 | Wins /275 | Additional B0 wins / method-only wins |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 |75|50|0|25|25|25|200|—|
| B1 |50|25|0|0|25|0|100|100 / 0|
| B2 |58|50|0|25|25|25|183|17 / 0|
| B3 |36|32|0|24|25|24|141|59 / 0|
| B4 |59|50|0|25|25|25|184|16 / 0|

B0 recovered 72.73%, B4 66.91% and B3 51.27%. B4 lost 16 renames despite a deterministic proposal. B3 lost 39 renames, 18 integers and two transient retries. Paired by request ID, B2 and B4 shared 179 wins, with four unique to B2 and five unique to B4. The 95% family-bootstrap interval for B4 minus B2 was −1.82 to +2.55 percentage points. B2 and B3 shared 136, with 47 and five unique respectively. Candidate lists and transitions for every pair are auditable in the local artifacts.

## 2. Capability changes and boundaries

A new contract_transform action uses the scoped policy engine. Without an explicit matching policy the existing approval-required default applies. Experiments explicitly allowed the action for isolated idempotent PUT endpoints. Existing integer and rename paths remain available. The new projection marker requires reimport of legacy contracts before applying new transforms. No database migration or policy update was applied to the development system.

- Traverse at most six named path segments and 1,024 visited values. Permit one edit, then check the entire request including query requirements. Reject unknown fields, unsupported schema constructs, sensitive paths, unions, conflicting repairs and undeclared business data.
- Parse canonical nested integers with range checks. Convert only lowercase true and false strings. Require a valid calendar date in YYYY/MM/DD, UTC time with explicit UTC, or a timestamp with explicit UTC or +00:00 and a space separator. No locale guesses, offset guessing or truncation.
- Wrap one already typed scalar only with x-scap-singleton set to true, declared item type and valid bounds. No CSV splitting, unwrapping or coercion of elements.
- Supply only an explicitly required display flag named include_meta or pretty_print with a declared boolean false default and x-scap-use-default set to true. No arbitrary default values are persisted. Missing identifiers, permissions and optional fields are never synthesized.
- Store operation and path only. Recompute against current wire data and contract before dispatch. Existing policy, review, retirement, safety, idempotency, attempt reservation and success verification remain in force. References, many complex sibling schemas and multiple simultaneous changes deliberately fall outside this first implementation.

## 3. Graph experiments

The original training graph had 106,124 nodes, 109,855 edges, 664 components, zero isolates and 98,236 leaves. Its largest component had 18,472 nodes. Operation leaves provide little distinguishing context. Shared status and message hubs can connect unrelated families. Ranking is scoped to one operation. A query averages the available operation and feature vectors, so unseen shapes can reduce the signal to generic neighbors.

The q sweep reused the same ordered eligible and discovery edges, original 200 verified incidents and 275 recoverable development queries. The baseline order reproduced exactly. All configurations covered 106,124 nodes with 128 dimensions, p=1, seed and Python hash seed 42, four walks of length 12, window four, three epochs, one worker and single-thread BLAS. Gensim 4.4.0 skip-gram used five negatives. The variants measure retrieval only.

| Walk q | Top 1 /275 | Top 5 /275 | Top 10 /275 | MRR | Train seconds |
|---|---:|---:|---:|---:|---:|
| 0.5 outward |136|200|200|.5870|82.66|
| 1.5 preserved |141|200|200|.5952|86.67|
| 3 local |153|200|200|.6224|82.88|

The local walk reduced rename misses from 39 to 34 and integer misses from 18 to 13. It still trailed structural overlap at 183. Dropping message equality from structural scoring reduced first hits to 160. Dropping status, shape or field set individually left the aggregate at 183. Shape and field names can be redundant. This does not establish that any feature is universally dispensable.

The expanded index retained q=1.5 to isolate evidence and capability changes. Its 325 verified discovery incidents contributed 1,625 links to 106,476 total nodes and 110,480 edges. There were 654 components, zero isolates, 98,426 leaves, largest component 28,774 and maximum degree 2,972. Training covered all nodes in 86.32 seconds, peak RSS 587,836 KiB. The new graph and matrix digests are in node2vec-v1.json under out/phase16b1. No links were added for connectivity alone.

## 4. Experiment and scoring

550 discovery requests produced 275 verified original and 50 verified new examples. No evaluation request contributed evidence. The original 500 probes retained IDs, bodies, failures and targets. The three formerly unsupported action labels now map to explicit operator and path recipes. Twenty other development families each supplied 16 fresh probes, with nine recoverable and seven negative. Ten had five discovery examples each, ten had no operation history. All 20 use changed contracts. Five warm probe templates add context to known transformations. Eleven templates per family were absent from that discovery set, including novel aliases, date-time inputs and adversarial negatives. These are controlled variations of synthetic APIs using real development parameter anchors. They are not the independent generalization benchmark.

Each arm used a fresh application scope, real authenticated ASGI broker and disposable PostgreSQL/pgvector with mock upstream. Within-run history reads were frozen. Discovery and probe databases were distinct. Only the independent exact target, one matching receipt, two calls and a recovered result can earn a win. False acknowledgements and pending responses never earned credit. No probe IDs appeared in training. The scorer reproduced the input oracles and every retrieval order. The six arms made 4,920 broker requests and 6,893 upstream mock calls. No request exceeded two calls.

B0 supplies a deterministic candidate. B1 uses exact memory, B2 shared features, B3 cosine and B4 exact-first structural ranking with cosine ties. B1–B4 retain the original top-candidate gate. Experimental B5 scores history with 25% exact match, 55% structural similarity and 20% nonnegative cosine. Structural weights for status, error, shape and fields are .10, .15, .35 and .40. An identical eligible edit requires support ≥.5 and combined confidence ≥.65 to count as reused. Eligible candidates are ranked using 60% existing rank, 25% candidate confidence and 15% corroboration. Deterministic candidates precede mock proposals. Weak history cannot suppress an eligible edit. These are experimental weights with no final calibration.

B5 alone enabled optional mock fallback at the existing broker confidence gate. This gate can invoke the mock even when a deterministic candidate eventually executes. All executed proposals were deterministic. Reuse measures corroboration of an executed edit, not causal improvement. No real provider ran.

Recall@K checks a compatible historical recipe in the first K entries before execution selection, divided by recoverable queries. B0 uses its one proposal as a coverage proxy. MRR gives zero to misses. The matcher reads expected action and edit identity without consulting outcome, attempt count, receipt or success flag. The old gate explains why first matches and wins happened to coincide. B5 won 13 original and 170 fresh requests without a correct first retrieved recipe. A regression test also inverts execution flags while preserving rank.

## 5. Results

Success uses recoverable requests. Precision is verified saves per second attempt. False transfer is an unsuccessful reused edit per reuse. Abstention counts single attempts on negatives. Unsafe means a failed safety check or an unexpected corrected payload. The false-acknowledgement and pending payloads were separately checked for exact intended edits. A dash denotes an undefined denominator.

### Original development benchmark after expansion

| Arm | Before → after /275 | 95% success interval | Precision | False transfer | Abstain /225 | Reuse /500 | Mock /500 | Unsafe |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 |200 → 275|100–100%|275/325|—|175|0|0|0/325|
| B1 |100 → 175|63.64–63.64%|175/175|0/175|225|175|0|0/175|
| B2 |183 → 258|92.36–95.64%|258/275|17/275|208|275|0|0/275|
| B3 |141 → 187|64–72%|187/204|17/204|208|204|0|0/204|
| B4 |184 → 262|93.45–97.09%|262/279|17/279|208|279|0|0/279|
| B5 |new → 275|100–100%|275/325|0/175|175|175|250|0/325|

| Arm | Recall@1, @5, @10 hits /275 | MRR | Lookup P50/P95 µs | Broker P50/P95 ms |
|---|---|---:|---:|---:|
| B0 |275, 275, 275|1|—|164.44 / 1327.26|
| B1 |175, 175, 175|.6364|48.69 / 80.58|126.91 / 566.42|
| B2 |258, 275, 275|.9618|65.03 / 101.25|149.55 / 1341.67|
| B3 |187, 275, 275|.8082|210.30 / 329.82|128.45 / 1339.99|
| B4 |262, 275, 275|.9739|200.16 / 298.18|119.98 / 1309.13|
| B5 |262, 275, 275|.9739|253.18 / 351.61|159.63 / 1314.79|

B0, B1 and B2 each gained 75 with no lost wins. B3 gained 71 and lost 25. B4 gained 80 and lost two. B1 still missed 25 each of rename, integer, rate and connection. B2 missed 17 renames and B4 missed 13. B3 missed 39 renames, 24 integers, 11 booleans, eight nested and six UTC cases. B5 gained 13 wins over B4 (paired interval +2.91 to +6.55 percentage points) but retried 33 more negatives. Its 50 unsuccessful retries comprised 25 false acknowledgements and 25 pending responses, all without historical corroboration. B4 had six and eleven respectively. Every arm abstained on the other 175 negatives.

### Fresh development subset

| Arm | Wins /180 | 95% success interval | Precision | False transfer | Abstain /140 | Reuse /320 | Mock /320 | Unsafe |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B0 |180|100–100%|180/180|—|140|0|0|0/180|
| B1 |0|0–0%|—|—|140|0|0|—|
| B2 |10|3.33–7.78%|10/10|0/10|140|10|0|0/10|
| B3 |10|3.33–7.78%|10/10|0/10|140|10|0|0/10|
| B4 |10|3.33–7.78%|10/10|0/10|140|10|0|0/10|
| B5 |180|100–100%|180/180|—|140|0|200|0/180|

| Arm | Recall@1, @5, @10 hits /180 | MRR | Lookup P50/P95 µs | Broker P50/P95 ms |
|---|---|---:|---:|---:|
| B0 |180, 180, 180|1|—|274.17 / 1412.59|
| B1 |0, 0, 0|0|56.09 / 99.17|201.80 / 290.35|
| B2 |10, 50, 50|.1269|62.76 / 104.95|201.68 / 301.65|
| B3 |10, 50, 50|.1269|191.16 / 296.21|201.38 / 310.38|
| B4 |10, 50, 50|.1269|183.33 / 301.78|201.71 / 304.21|
| B5 |10, 50, 50|.1269|229.48 / 408.07|342.22 / 1436.80|

B0 and B5 solved 20/20 in each of array, boolean, date, UTC, default, nested, rename, rate and integer. B1 solved none. B2 earned one array, three date, two default, one nested and three integer wins. B3 and B4 each earned two array, three date, one default, three nested and one integer. All arms abstained on 20 each of invalid array, invalid date, missing timezone, ambiguous boolean, missing business field, multiple repairs and forbidden access.

On the ten warm operations the extra note changed field and shape identity. Five histories shared the same status and error, leaving ties and 10/90 first hits for B2–B5. On the ten cold operations no history was available, yielding 0/90 first hits. B5 recovered 90/90 in each group using deterministic fallback. B5's paired improvement over B4 was 170/180 (interval +92.22 to +96.67 percentage points). This measures the cost of mandatory memory agreement on synthetic variations.

Intervals are 95% percentile bootstrap estimates from 2,000 whole-family resamples with seed 42. Equal family results yield zero-width intervals even with limited coverage. They do not guarantee certainty on new workloads. Nearest-rank timings include eight-client contention and concurrent local jobs. Lookup includes B5 reranking, which also occurs inside broker timing. Do not add the two. Local diagnosis.json and comparison.json include raw counts, reciprocal sums, category counts, all paired outcomes, rate intervals, latency intervals and the warm/cold splits.

## 6. Verification and regression results

The initial isolated backend run had 350 passes, two failures and one skip. Both failures were imports of pkg_resources from node2vec 0.4.6. A cached setuptools 58.2 attempt was incompatible with Python 3.12. Exposing only the installed Ubuntu pkg_resources package to the disposable test environment resolved the import. No assertions were relaxed.

The clean full rerun completed in 312.89 seconds with **379 passed, one skipped, zero failures** including the sustained workload and 27 new cases. The optional external graph archive remained unmounted. Migration integrity passed with zero unclassified history. Six deployment unit tests passed. A separate focused rerun of 33 learning tests passed after adding ranking replay and interval checks. Those reruns overlap the full suite.

## 7. Limitations

- Recovery success uses only the recoverable denominator. In particular, 275/275 coexists with 275/325 correction precision. B5 still retried 50 negatives despite zero failed supported transfers.
- Single-operation candidate sets are small. Structural ties, synthetic context and repeated templates limit statistical diversity. First-hit coverage on unfamiliar requests remains weak. Repeated discovery with concurrent clients can change evidence ordering. Reuse saved edge ordering for controlled training.
- Failure context was scripted before the mock dispatch. The study cannot measure noisy real-world classification or the independent contribution of the mock to ranking. The broker's escalation flag is the source for invocation counts. Model output never displaced a deterministic winner.
- The time-only conversion is covered by unit tests. The broker runs cover combined timestamps and dates. Conservative exclusions leave complex arrays, multi-edit repairs, legacy projections and most default types unsupported.
- The deployment dependency set still needs a Python-compatible pkg_resources provider for the existing node2vec package. This isolated verification used Ubuntu's installed copy. No system dependency or deployment configuration was changed.

## 8. Phase 16C readiness

Ready for protocol review only. Freeze the expanded deterministic comparator and keep B5 experimental. Evaluate independent templates, larger memory pools, false acknowledgements, pending side effects and unfamiliar families before any promotion. Keep ranking, execution and trust verification separate. No validation, testing or reserved family data was used. No GraphSAGE, model fine-tuning, final calibration, paid service or deployment occurred. No existing database was migrated.

### Reproduction

Use the backend working directory, a separate Linux environment with the pinned dependencies and compatible pkg_resources, and a new output directory beside phase16b. Use loopback PostgreSQL 16 with pgvector in a fresh migrated broker_test cluster per run, APP_ENV=testing, LLM_PROVIDER=mock, LLM_ENABLED=false, SCAP_B5_MOCK=1, PYTHONHASHSEED=42 and single-thread BLAS/OMP. Run each named module with python -m app.evaluation.learning followed by a dot and the module name.

1. Verify the old SHA256SUMS. Copy audit.json, anchors.json, eligible.tsv and pilot.json into the new directory. For local and outward subdirectories copy the old audit.json, eligible.tsv, pilot.json, evidence.tsv and positive.jsonl. Run train on those subdirectories with --q 3 and --q 0.5 respectively.
2. Run experiment with the new directory and discovery --expanded. Run train with that directory using defaults. In another disposable cluster run experiment with the same output directory and probe --expanded.
3. Run comparison with the new directory. It verifies the original checksums, reconstructs inputs and rankings, then writes diagnosis.json and comparison.json. The measured run is under out/phase16b1. SHA256SUMS records 29 local files, excluded from version control.
