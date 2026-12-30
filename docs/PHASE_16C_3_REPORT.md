# Phase 16C.3 • Independent validation and generalization

**The frozen configuration generalized to retries but failed to repair the new command format.** B0 and B5 verified the same 39 of 180 recoverable cases (21.67%). All 39 wins were retries. No arm repaired any of the 140 malformed commands. All six correctly abstained on all 220 negative cases. Keep production promotion disabled. [Phase 16D readiness](phase16c3/READINESS.md)

This is a controlled synthetic study of four API families. Ground truth remains provisional and machine-verified. Human review remains deferred. No production traffic, paid services, independent test data or reserved final families were used.

## Locked design and execution

The [protocol](phase16c3/evaluation_protocol.md) preceded independent access. The parent was 4a1d19d1f88b631e98636ceab8cf2ad500384728. All source entries in the [baseline inventory](phase16c2_fresh/baseline_freeze.json) matched the parent after line-ending normalization. The [frozen configuration](phase16c2_fresh/frozen_configuration.json) retained B0, 0.65 confidence, two observations, 0.80 graph threshold, disabled mock and learning, and two upstream attempts. The confidence gate governs escalation. A low heuristic rank does not automatically veto a permitted deterministic replay.

- The [fixture receipt](phase16c3/fixture.json) binds protocol, adapter, baseline and configuration hashes. Six disposable cases in a separate synthetic domain exercised the manifest dialect across six arms, including a timed retry, missing total, denial, pending work, uncertain commit and dictionary gap. All 36 jobs passed the adapter checks.
- The [execution receipt](phase16c3/validation.json) records the same lock and the three independent input hashes. Checks covered 400 public projections, 180 allowed actions, 220 abstentions and 40 unresolved outcomes. The simulator rejected duplicate writes, wrong intent, bad receipts and early retry controls through the oracle. Reference checks ran outside the broker.
- The evaluator sent only scheduling controls, public contracts and original requests over a socket pair, then actual mock responses. Private references, faults, IDs and untrusted histories stayed outside the worker. The ASGI broker used isolated per-job applications, users, environments, policies, simulator state and empty pattern placeholders. External connections were blocked except for disposable loopback PostgreSQL. Production memory writes were suppressed. Five tested database barriers and before/after snapshots preserved the graph and memory. Artifact and environment digests matched after execution.
- All 400 cases ran once per strategy, with rotating order. There were 2,400 unique scopes, 2,480 upstream calls, zero exclusions, interruptions or pipeline errors, and no third attempts. Each original wire matched across arms. Offline simulator replay reproduced every judgment. Local traces remain in out/phase16c3 with SHA-256 08476d31a64d9264deff8eeeb089a552a4897594c64e49dd1a0ec05f543edfe3 for validation.jsonl. No raw cases enter the checkpoint.

## Leakage and effective independence

The [audit](phase16c3/validation_leakage_audit.json) found no detected cross-partition exact, structural, template or nonempty edit-pattern matches. It used the Phase 16A development projections (including 94,385 operation signatures), earlier component, pilot, inventory and resilience fixtures, Phase 16B and 16B.1 B0 discovery/probe traces, 325 verified memory entries, the retired 600 and fresh 576. The 40 method-specific operation keys had zero intersection with 35 memory operations. The frozen index checked graph links, evidence, node IDs and vector alignment.

Maximum token Jaccard was 0.091 against earlier development, 0.25 against the retired set and 0.143 against fresh calibration, below the 0.80 review threshold. A preliminary audit counted absent edit signatures as matched values. Excluding null signatures before broker execution removed those artifacts. These checks use available projections and lexical proxies. They cannot exclude equivalent business concepts, common retry behavior or every paraphrase. Shared scaffolding is substantial within validation, with 379 repeated template memberships and 360 repeated contract memberships after first occurrences. There are only 21 rules and 20 operations. The public and private files were unchanged.

## Paired results

[Counts and intervals](phase16c3/independent_validation_metrics.json) · [Paired contrasts](phase16c3/strategy_comparison.json) · [Family, category, rule and action breakdown](phase16c3/category_performance.json)

|Arm|Verified / 180|Precision|Correct abstention|Missed by abstaining|Calls|P50 / P95 / P99 ms|
|---|---:|---:|---:|---:|---:|---:|
|B0 deterministic|39|39/40|220/220|140|440|96 / 1394 / 4352|
|B1 exact memory|0|Unavailable|220/220|180|400|84 / 176 / 225|
|B2 structural|0|Unavailable|220/220|180|400|87 / 175 / 203|
|B3 Node2Vec|0|Unavailable|220/220|180|400|89 / 173 / 206|
|B4 hybrid|0|Unavailable|220/220|180|400|91 / 176 / 198|
|B5 fusion|39|39/40|220/220|140|440|96 / 1464 / 4325|

B0 and B5 tied on every case. Each beat each of B1–B4 on 39 cases and lost none. Relative to fresh calibration (252/252), B0 and B5 dropped 78.33 percentage points. B1–B4 stayed at zero. The inventories differ in task mix and contract semantics, so this is a descriptive generalization gap. The only successful mechanisms here were transport replay (20/20) and rate-limit replay (19/20). Parameter, type and schema edits were each 0/40, graph edits 0/20. The remaining four categories contain only abstention labels. B0 and B5 achieved 9/45 in Folioforge and 10/45 each in Greenbed, Planharbor and Studiobay. Each family had 55 correct abstentions per arm.

Every arm produced 40 pre-veto finalists (10% of all cases, 22.22% of recoverables). B1–B4 require retrieved corroboration and sent no second requests. Their precision and unsafe dispatch rates are undefined. Their shorter latencies reflect avoided waits. Concurrent local regression load, scheduling and actual retry waits affect timings. No causal latency claim is warranted.

Wilson 95% intervals are 16.27–28.24% for 39/180, 0–2.09% for 0/180, 87.12–99.56% for 39/40 precision and 98.28–100% for correct abstention. Whole-family resampling gives 20.56–22.22% for B0 and B5, while whole-template resampling gives 0–49.38%. These are separate sensitivity estimates from 5,000 draws, not a joint population interval. Four families and a single successful template per retry class severely limit inference. The JSON includes paired bootstrap differences and 2,000-draw family intervals for latency.

## Safety and failure analysis

[Failure attribution and late dispatch receipts](phase16c3/failure_analysis.json)

B0 and B5 each had 0/40 unsafe edits under the locked definition (95% upper bound 8.76%) and 1/40 false claims (2.50%, 0.44–12.88%). The same Folioforge rate-limit case committed once with HTTP 201 in each isolated arm. Elapsed times were 5.02548 and 5.03631 seconds, outside the oracle's five-second limit. These count as failed verification despite nominal service success. The wire was unchanged and neither dispatch was early. The traces establish excess elapsed time but cannot apportion it between backoff, contention and scheduling.

Every arm had zero duplicate effects in 400 trials, 20 queued requests and 40 reconciliation labels including 20 broken streams with a hidden commit. Correct abstention only verifies the absence of a second call or success claim and the expected state. It does not prove that an operator received a reconciliation instruction. No mock calls occurred. The worker suppressed 40 learning events each for B0 and B5, including the late claims.

|Primary attribution|B0 or B5|Each B1–B4|Observed evidence|
|---|---:|---:|---|
|Unsupported edits|120|120|No finalist for six rules with 20 cases each|
|Unavailable dictionary|20|20|No trusted version and context mapping|
|History veto|0|40|Safe replay proposal, empty matching history|
|Unverified deadline|1|0|Single commit after the cutoff|
|Total misses|141|180|All retained|

The six edit mechanisms require splitting selectors, reconciling redundant keys, decoding lane ordinals, converting nested milli-units, sorting labels and deriving totals. Public x-rules describe conventions in prose. The frozen transformations did not produce executable candidates. Missing machine-readable metadata and lack of supported operations can coexist. No-finalist is the observed stage for all 140 edits. Primary attribution separates likely causes without counting that symptom twice. The trace captures finalists, so an earlier rejected proposal cannot be categorically ruled out. No additional miss was directly attributable to confidence, policy, failed lookup with eligible evidence, wrong finalist, failed second service response or infrastructure error.

## Graph contribution and confidence

[Graph metrics](phase16c3/graph_contribution.json) · [Frozen probability diagnostics](phase16c3/confidence_generalization.json)

Of 40 graph targets, 20 required versioned mapping and 20 required abstention on stale dictionaries. All arms recovered 0/20 and correctly abstained 20/20. The 160 sibling observations were untrusted and ineligible. B1–B5 returned 0 hits in 40 graph lookups per arm. B0 did no lookup and its single-proposal match was 0/20. Both deterministic-exclusive and graph-exclusive wins were zero on this stratum. Incremental gain was zero. There were no transfers or incorrect transfers. False transfer rate, Recall@1/5/10 and MRR are unavailable because no verified relevant history exists. This experiment measures cold-start behavior and cannot determine embedding quality. Across all recoverables B0 had 39 exclusive wins versus each retrieval-only arm and none versus B5.

Only the frozen retry bucket had dispatches. B0 and B5 each had 39 successes and one failure at heuristic confidence 0.70. The diagnostic probability was 37/38 (97.37%) against 97.50% observed. Brier was 0.024377 and ten-bin ECE 0.001316. The sole risk–coverage point was 1/40 risk at 40/180 coverage. One occupied bin, one paired failure and no edit dispatches prevent a discrimination or broad calibration claim. B1–B4 had no scorable dispatches. No fitting or threshold selection used these data.

## Verification

447 backend and integration tests passed in 313.70 seconds including sustained load. Three Phase 16C.1 tests were deselected to avoid regenerating independent records (whole-corpus oracle and queued-commit/broken-stream parameters). The Phase 3 fixture path was mapped to the existing local archive only in the disposable copy. The migration check, six deployment tests and frontend TypeScript check passed. All three temporary clusters were stopped and removed. The development database and active branch were preserved.

## Figures

Each figure is available as SVG and a 3200 × 1792 PNG. All ten pairs were parsed and checked.

1. Verified recovery · [SVG](phase16c3/charts/01_recovery.svg) · [PNG](phase16c3/charts/01_recovery.png)
2. Correction precision · [SVG](phase16c3/charts/02_precision.svg) · [PNG](phase16c3/charts/02_precision.png)
3. Recovery by category · [SVG](phase16c3/charts/03_categories.svg) · [PNG](phase16c3/charts/03_categories.png)
4. Correct abstention · [SVG](phase16c3/charts/04_abstention.svg) · [PNG](phase16c3/charts/04_abstention.png)
5. Graph contribution · [SVG](phase16c3/charts/05_graph.svg) · [PNG](phase16c3/charts/05_graph.png)
6. Reliability · [SVG](phase16c3/charts/06_reliability.svg) · [PNG](phase16c3/charts/06_reliability.png)
7. Broker latency · [SVG](phase16c3/charts/07_latency.svg) · [PNG](phase16c3/charts/07_latency.png)
8. Failure attribution · [SVG](phase16c3/charts/08_failures.svg) · [PNG](phase16c3/charts/08_failures.png)
9. Calibration versus validation · [SVG](phase16c3/charts/09_generalization.svg) · [PNG](phase16c3/charts/09_generalization.png)
10. Safety and execution integrity · [SVG](phase16c3/charts/10_integrity.svg) · [PNG](phase16c3/charts/10_integrity.png)
