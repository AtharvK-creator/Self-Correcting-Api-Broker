# Phase 16C.1A and 16C.2 verification

**Technical checks passed. Calibration is provisional and restricted to deterministic retries. Stop before 16C.3.** All ground truth is generated and machine-verified. Human review is deferred. The 126-case review file remains untouched. No independent validation records (400), reserved families or Phase 16D inputs were opened. The previous manifest was read as metadata. No checksum claim is made about current bytes of sealed files. The freeze and earlier checkpoints remain in place.

## Isolation and integrity

The loader allows exactly the three calibration files and manifest, checks pinned SHA-256, inventory and public views, and challenges the oracle on all 600 distinct IDs across six families and 21 templates. It checks 60 untrusted sibling histories without supplying them as positive memory. Of 270 recoverable cases, 30 have equivalent alternatives. All 300 allowed actions passed. Each rejected a bad receipt, duplicate write, incorrect committed job and silent intent change. All 30 early retry challenges failed as intended. Scope changes and third attempts were rejected on all 600. The 330 abstention cases include 60 with uncertain business effects.

A separate evaluator runs the mock service and keeps the answer key. Only contracts, original requests, opaque job numbers and method settings go to the broker process. It sees responses after dispatch. The parent checks wire identity, elapsed time, receipt and ledger. Both ends limit attempts to two. Later offline replay matched every scored trace. This is process and data-flow isolation on a trusted machine, without an adversarial filesystem sandbox.

The worker uses local ASGI requests, real registry parsing, safety checks and retry timing, synthetic developer identities and auto-eligible fixture policies. Transport is a socket pair. Python socket connections are restricted to the disposable database. Only the mock provider is available to B5. Each job has its own scope. In the first canary run, migration 0003 rejected a missing pattern reference. The final harness provisions empty FK placeholders before locking tables. No constraint was removed. Database triggers blocked five deliberate write probes per run. Graph nodes and patterns each stayed at 21, 3,600 and 600 respectively in the three separate runs. Edges, embeddings and recovery cases stayed empty. Learning hooks discarded 118 baseline, 57 control and two canary success writes. No pipeline errors occurred in the completed runs. The graph index reads frozen development evidence only. The adapter does not exercise persistent learning.

The 21 technical canaries covered all mechanisms and were excluded from metric totals. Five initial tests passed before calibration. The full comparison rotates method order across all 600 cases. A second B5 run disabled mock escalation on the same cases. No external requests, training, deployment, development database writes or production changes were needed.

## Results on calibration data only

Recovery uses 270 eligible cases. Precision counts verified outcomes per actual second dispatch. Correct abstention requires a single call, no success claim and the expected resulting state. This measures behavior and cannot establish that the broker explicitly recognized a reconciliation requirement. All arms abstained correctly on 330/330. No unsafe dispatch or false claim occurred. A dash indicates no denominator.

|Method|Recovered|Precision|Mock calls|Broker p50 / p95 / p99 ms|Lookup p50 / p95 / p99 microseconds|
|---|---:|---:|---:|---|---|
|B0 deterministic|59|59/59|0|262.7 / 1973.7 / 2686.8|0.9 / 1.4 / 1.6|
|B1 exact|0|—|0|254.6 / 386.5 / 513.2|75.0 / 112.2 / 288.0|
|B2 structural|0|—|0|255.0 / 392.6 / 486.0|74.3 / 122.6 / 265.8|
|B3 Node2Vec|0|—|0|254.5 / 388.5 / 438.4|191.3 / 344.2 / 567.6|
|B4 hybrid retrieval|0|—|0|255.8 / 391.6 / 494.2|187.8 / 335.4 / 532.4|
|B5 fusion|59|59/59|240|288.8 / 1913.5 / 2650.9|239.1 / 423.9 / 847.4|
|B5 mock off|57|57/57|0|222.4 / 1961.6 / 2503.1|246.6 / 472.8 / 891.5|

Times include local contention with other tests, ten worker slots, IPC and real backoff. They are descriptive. B0 lookup measures timer overhead. Each method saw 60 deterministic proposals. The B0 proposal hit proxy was 60/270 for Recall@1, @5 and @10 and 0.2222 MRR. One proposed retry was deferred, demonstrating separation from execution. B1–B5 retrieval lists were empty by endpoint scope, so all retrieval recalls and MRR were zero. Reuse was 0/600 in each arm and false transfer was unmeasurable. B1–B4 require matching history. B5 retained deterministic candidates. This evaluates cold-start behavior only. The adapter fails closed if evidence or a new action family appears. A future evaluation needs separate scoring for those paths.

|Category|B5 verified / eligible|Correct abstention|Mock calls|
|---|---:|---:|---:|
|Parameter|0/60|—|60|
|Type|0/60|—|60|
|Schema|0/60|—|60|
|Graph|0/30|30/30|30|
|Rate|29/30|15/15|0|
|Transport|30/30|30/30|0|
|Access|—|45/45|0|
|Business|—|60/60|0|
|Unrecoverable|—|60/60|0|
|Unsafe|—|90/90|30|

B5 recovered 21.85% of eligible cases (Wilson 95% interval 17.34–27.16%) and 59/600 overall. Its 59/59 precision has a 93.89–100% Wilson interval. Cluster resampling of recovery with 5,000 draws gave 21.11–22.22% by family and 0–53.94% by template. The wider template interval reflects reliance on two mechanisms. Small related groups limit inference. Local metrics.json includes raw counts, Wilson intervals, latencies, categories, families and templates by method.

The 210 eligible edits had no dispatchable proposal. Threshold changes cannot recover these missing transformations. All 240 mock invocations yielded no verified correction. All four paired differences occurred on rate-limit jobs that never invoked the mock. Three favored baseline and one favored control. Disposable audit logs show two temporary upstream pauses across B0 and B5 combined and three in control. Random backoff and admission timing remain active. This comparison cannot attribute those differences to escalation. The strict paired-equivalence criterion failed, so the frozen experimental B5 setting retains the mock.

## Confidence calibration and reliability

The probability target is verified success conditional on a safe dispatched correction. Only B5 calibration observations enter the chosen fit. Group by provenance, action and confidence decile, with Beta(1,1) smoothing. Unseen groups are unsupported. The sole observed group was deterministic retry at heuristic confidence 0.70, gate score 0.42 and zero historical evidence. Its fitted estimate is 60/61 (98.36%). This describes 59 successes with zero observed dispatch failures. It does not predict the probability of recovering an arbitrary failure. No discrimination or safe promotion threshold can be inferred.

|Reliability diagram, equal-width bins|n|Mean prediction|Observed|Brier|ECE|
|---|---:|---:|---:|---:|---:|
|Neutral reference [0.5, 0.6)|59|0.5000|1.0000|0.250000|0.50000|
|Leave one family out [0.9, 1]|59|0.98045|1.0000|0.000382|0.01955|
|Leave one template out [0.9, 1]|59|0.96824|1.0000|0.001009|0.03176|

Other bins are empty. The neutral reference is a statistical comparator. The raw rank and confidence heuristics have no probability interpretation. Cross-fitting excludes each group from its own fit. These are internal diagnostics only. Adding the probability as metadata changes no decisions, so before and after dispatch, precision and recovery counts are identical.

At raw cutoffs 0, .55, .65 and .70, proposal coverage is 60/600, dispatch coverage 59/600 and precision 59/59. At .75, .80 and 1 coverage is zero and precision undefined. All 63 offline gate combinations gave zero sufficient proposals across thresholds .55/.65/.75, minimum evidence 1/2/3 and seven weight or risk settings. Each weight was separately increased by .05 then normalized, or risk increased by .05. Replay-only candidates bypass escalation. No graph evidence existed at .70/.80/.90. Failure match was constant. Graph contribution, classifier reliability, evidence weighting and improved abstention or escalation thresholds are therefore unidentified. Retain the existing settings and safety policy. No additional arm was promoted.

## Verification and reproducibility

**Regression status remains open.** The backend and integration run with sustained workload had 387 passes, one optional graph archive skip and one failure in 299.39 seconds. Excluded tests/test_phase16c1.py because it constructs the sealed split. The final targeted suite passed eight tests including overlapping checks. Six deployment checks and migration validation passed. The original benchmark Python files match checkpoint 86606b8.

Phase 13 test_sustained expected recovered and got recovery_failed. The first log shows wall time reversing during a request. A clean isolated rerun failed in 62.49 seconds. Its audit recorded 30 candidate selections, then a retry deferred for exhausted API correction budget 57.94 wall-clock seconds after the first selection. The test schedules bursts using monotonic time while admission uses a rolling wall-clock minute. Clock divergence is plausible. Its cause has not been established. No limits or tests were relaxed. Repeat the unchanged soak under a stable clock before clearing this issue. All six temporary clusters were stopped and removed.

The calibration scripts are separate from production. From backend in the offline Linux evaluation environment with PostgreSQL 16 and pgvector, use `bash scripts/phase16c2.sh` for a fresh output directory. The wrapper received a syntax check. The component commands were run separately. Fresh timings, IDs and jitter can vary. For deterministic rescoring of existing evidence use `python -B -m app.evaluation.calibration.metrics ../out/scab-bench-v1 ../out/phase16b1 ../out/phase16c2`. The scorer checks five graph and memory artifacts against the pinned prior freeze and rejects changed traces. Repeated scoring reproduced these local SHA-256 values.

|Artifact|SHA-256|
|---|---|
|Calibration records|49b1e7d4ab4a7cb1438c3e4b0e2e46b7f5fed416152b942eb709d3116768de5f|
|Dataset manifest|f51f99303313b317d857336f4bb2661f25c966321bc94e0ec0d5f898aa522c4e|
|Baseline trace|8aff86e3e6eda9a1fc932bb5345927d2413c16b261883f35437a23a7ccc9bfa6|
|Control trace|9a5435d00052e5339ddc4035ecd3b478f9a19ff86b040854ad399ae1dcf17cc4|
|selected.json|30049131c3809531a040e3c9b1e7f922b10a7acce987c9c5173eb72a66adc7a4|
|metrics.json|4aecfcebe45fb56686bfe9c848158c87cc84540d1ac4e95f3018dbdd326f4f99|

Keep evaluation outputs local under out/phase16c2. Human review, regression clearance and evidence for non-retry actions remain outstanding. No independent validation has run.
