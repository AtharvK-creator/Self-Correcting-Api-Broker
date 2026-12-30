# Phase 16C.2 fresh confidence calibration

**Retain B0 and disable mock escalation for the frozen evaluation configuration.** B0 and B5 each verified 252 of 252 eligible recoveries. B5 made 288 mock calls without producing a single candidate. Its paired mock-off execution removed all 288 calls with identical requests, candidates, receipts, ledger effects, outcomes and safety decisions. No method gained a recovery from calibration. No changes were deployed.

[Baseline metrics](phase16c2_fresh/baseline_metrics.json) · [Calibrated metrics](phase16c2_fresh/calibrated_metrics.json) · [Paired analysis and fold data](phase16c2_fresh/calibration_comparison.json) · [Frozen configuration](phase16c2_fresh/frozen_configuration.json) · [Adapter verification](phase16c2_fresh/ADAPTER_VERIFICATION.md) · [Readiness](phase16c2_fresh/READINESS.md)

## Design and evidence

The run used the new, frozen command-intent-v2 inventory exclusively for fitting. It consists of 576 scenarios across 12 synthetic API families, 144 operation contracts and 16 mechanisms. The retired 600 cases did not enter the fit. The original implementation was checked against fefc2c5. No transformations or new recovery capabilities were added. The [baseline freeze](phase16c2_fresh/baseline_freeze.json) records the predeclared probability target, grouped design, parameter grid, selection rule, software versions and checksums.

The development database was not used. Each arm ran the ASGI broker against an isolated local service with the frozen structural mock available only to B5. Baseline execution covered 3,456 jobs. A separate mock-disabled B5 execution covered 576 more. Before those executions, 18 disposable fixture trials and five adapter tests passed. All benchmark labels remain provisional, with no human approvals. No independent or final test scenarios were used.

## Before and after

|Strategy|Repairs / 216|Retries / 36|Correct abstentions / 324|Precision|Mock calls before → after|Recovery before → after|
|---|---:|---:|---:|---:|---:|---:|
|B0 deterministic|216|36|324|252/252|0 → 0|252 → 252|
|B1 exact memory|0|0|324|undefined|0 → 0|0 → 0|
|B2 structural graph|0|0|324|undefined|0 → 0|0 → 0|
|B3 Node2Vec|0|0|324|undefined|0 → 0|0 → 0|
|B4 hybrid retrieval|0|0|324|undefined|0 → 0|0 → 0|
|B5 experimental fusion|216|36|324|252/252|288 → 0|252 → 252|

Only B5 changed execution settings. Its after column uses the separate control run. B0–B4 retained their baseline traces. The comparison file distinguishes unchanged results from re-execution. The main denominator for success is 252 eligible failures.

- B0 and B5 recovery and correction precision were 100% (Wilson 95% interval 98.50–100%). Repair success was 216/216 (98.25–100%), retry success 36/36 (90.36–100%). Recovery for B1–B4 was 0/252 (0–1.50%). Their precision is undefined because no second dispatch occurred.
- Correct abstention was 324/324 (98.83–100%) per arm. It measures a single call without a false success or unintended effect. No false recovery claims or unsafe corrections occurred. For the executing arms those rates were 0/252 (0–1.50%). Duplicate effects were 0/576 (0–0.66%) per arm. No request exceeded two attempts.
- Each arm generated a safety-passed finalist on 252/576 (43.75%, 39.75–47.83%), covering all eligible cases before history filters. Candidate generation is measured at the pre-execution hook. B1–B4 require a matching retrieved recipe, so candidate generation did not translate into dispatch for those methods.
- No graph-transfer scenarios were in the inventory. All operation keys lay outside the 35-operation frozen evidence pool. Retrieval coverage was 0/576. Graph-exclusive gains were 0/252 overall. Transfer-specific recovery and incorrect-transfer rates are undefined with no attempted transfers. No evidence supports weakening the endpoint boundary.
- B0’s single-proposal match proxy was 252/252 at Recall@1, @5 and @10 with MRR 1.0. B1–B5 retrieved no records, so all three history recalls and MRR were zero (0–1.50% for binary hits). The proxy compares the proposed wire to the allowed set before outcome verification. B5 recovered via deterministic fallback. Its empty retrieval does not contradict its successful executions.
- B5 mock escalation fell from 288/576 (50%, 45.93–54.07%) to 0/576 (0–0.66%). Avoidance rose from 50% to 100% (99.34–100%). The 288 calls were eight abstention mechanisms with 36 cases each. All produced zero mock candidates. There was no reduction in upstream dispatches. This says nothing about paid providers.

### Sufficient and insufficient evidence

The 216 repairs had explicit envelope, symbol, conversion or structural constraints that determined a correction. The 36 retries had an idempotent request and bounded delay. Of the negative cases, 144 lacked a unique intent because of absent payload, duplicate destination, missing grade or plural grade. The other 180 involved extra data that could not be discarded, an expired revision, incompatible dimensions, a fractional input outside the declared conversion domain or an out-of-range quantity. Neither group was excluded or relabeled. No business values were inferred. This descriptive grouping did not enter fitting.

### Observed latency

|Arm|P50 ms|P95 ms|P99 ms|
|---|---:|---:|---:|
|B0|128.1|3286.7|3391.1|
|B1|107.2|161.5|225.3|
|B2|106.5|159.9|227.8|
|B3|107.6|157.1|221.0|
|B4|108.6|158.2|213.0|
|B5 before|157.3|3280.9|3422.5|
|B5 mock off|77.5|3142.1|3965.6|

B0 median latency was 189.5 ms for edits, 3361.8 ms for retries and 98.9 ms for abstentions. The three-second maintenance wait drives the upper tail. B5 mock-off P99 increased in this run. Separate clusters, concurrent local load and randomized backoff prevent a causal speed claim. Both metrics files include 95% intervals from 2,000 whole-family resamples for each arm. For example, B0 P50 was 111.7–143.2 ms and P99 was 3382.3–3913.7 ms. Wilson intervals elsewhere describe case frequencies. Family and template dependence limits generalization.

## Calibration analysis

The fixed probability target is **verified success conditional on an eligible second dispatch**. Abstentions and history vetoes are outside this target. Confidence and ranking heuristics are not probabilities. All eligible dispatches succeeded. These data cannot identify discrimination between successful and failed candidates or justify a probability gate. Descriptive probability diagnostics are included for the predeclared estimators.

### Leakage prevention

Families and mechanisms form a crossed design. A conventional split grouping both would connect the entire inventory. Instead, each of 48 held blocks contains one family and one four-mechanism profile, with 12 cases. Training excludes the entire held family and the entire held profile, leaving 396 rows from 11 families and three other profiles. The 168 rows sharing just one dimension are omitted in that fold. Each row receives exactly one held prediction or abstention. Fold assertions reject overlap by family, template, route or ID. No copies of the same job from different strategies are pooled as extra evidence.

The mock choice in each fold used only training pairs. Every fold selected mock off, with zero held outcome differences. The score estimator fits the B5 dispatch population, identical to B0 here. It uses Beta(1,1) smoothing by provenance, action and confidence decile. In 72 held cases the action bucket was unseen, so the fold's pooled training estimate was used for diagnostics. The final artifact prohibits production extrapolation. It preserves the predeclared action table as metadata only.

|Held predictions, n = 252|Mean predicted|Observed|Brier|ECE|
|---|---:|---:|---:|---:|
|[Neutral reference](phase16c2_fresh/reliability_neutral.svg)|50.00%|100%|0.250000|0.500000|
|[Pooled training estimate](phase16c2_fresh/reliability_pooled.svg)|99.22%|100%|0.00006673|0.007801|
|[Action and confidence estimate](phase16c2_fresh/reliability_grouped.svg)|99.11%|100%|0.00007988|0.008856|

The neutral reference is a statistical comparator. There was no previous probability baseline for this inventory. The pooled estimator performed slightly better than the action estimator. Each reliability diagram has one occupied bin out of ten equal-width bins. Small errors reflect one-class outcomes and smoothing. They do not establish production calibration. Final score-only estimates are 181/182 for contract transformations and 37/38 each for spelling aliases and retry proposals.

### Parameter decisions

- Candidate and abstention screening used reject-only replay. Confidence floors 0, .60 and .70 kept all 252 dispatches. Floors .80 and .90 lost all 36 valid retries. A .95 floor lost every dispatch. No added filter improved precision. Keep the original decision rules.
- The initial escalation gate uses .65 and two verified observations. The 54 offline gate combinations covered .55/.65/.75, evidence counts 1/2/3, and six weight settings. Each of the five weights was increased independently by .05 and normalized alongside the unchanged comparator. Scores spanned .3476–.4524 and verified support was zero. No combination made the gate sufficient. Disabling the mock was measured by actual paired execution.
- The ranking weights remain .30 graph similarity, .25 history, .20 schema, .15 failure match and .10 provenance. Each dispatch had only one eligible finalist. Fusion and ranking tradeoffs are unidentified. Graph cutoffs .70/.80/.90 all had zero eligible records, so .80 remains frozen. Zero graph support cannot be solved by threshold tuning.
- The selector required paired equivalence and fewer invocations to disable the mock. It preferred the deterministic baseline on ties. The after metrics preserve B5 as a research comparison. No production strategy or safety policy changed.

## Verification and stop point

The backend and integration suite passed 442 tests in 312.50 seconds, including sustained load. Three tests were deselected to avoid reconstructing sealed independent cases. These were the whole-corpus Phase 16C.1 test and its queued-commit and broken-stream parameters. The existing Phase 3 graph archive ran via a fixture-path substitution in the disposable copy. The migration check, six deployment checks and frontend TypeScript check passed. Ten focused tests passed separately, including the five original adapter checks and five later scoring checks. Counts overlap. All four disposable clusters were stopped and removed.

Repeated offline scoring reproduced all four output digests. Local raw traces and job receipts remain in out/fresh-calibration. The checkpoint includes the aggregate reports and diagrams. The deployment database and previous checkpoints were preserved.

|Output|SHA-256|
|---|---|
|baseline_metrics.json|a295704211bbdbea2263fe6fb32dd12fb9f921220c88f430d553f2af8f4f212a|
|calibrated_metrics.json|59295a15d5acb6c0e0f91ea3b7cd991daadefa394b9b7a74410d426df0b946c2|
|calibration_comparison.json|be6d5554fec9acd4614fd372a8b73877f8b20b14266ae5936aa6c41701a400ab|
|frozen_configuration.json|d6845dfbad0d335b3b26eab4174f3dcae0e29ada7dccc84176ff21629a236a89|

**Stop before Phase 16C.3.** The decision configuration is frozen for separate evaluation. The probability table is exploratory, graph transfer remains unevaluated, and the next split needs its own verified loader. No new remediation phase was created.
