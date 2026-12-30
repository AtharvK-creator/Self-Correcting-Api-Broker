# Phase 16C.2 remediation verification

**Development checkpoint only. Stop before 16C.3.** The original provisional fit and measurements remain frozen at 15afbfa. All 600 calibration cases are now development evidence because their failures were inspected. Generated labels remain provisional and machine-verified. No human judgments were supplied. The 400 independent records, 126-case human review material, reserved families and Phase 16D inputs were kept sealed. There was no refit, external service, paid provider or deployment.

## Retry quota and sustained load

The Phase 13 test issues 61 pairs two seconds apart on a monotonic schedule. Each pair needs one correction. The rolling quota allows 30 per API per wall-clock minute. The previous isolated audit showed the 31st correction arriving only 57.94 wall-clock seconds after the first reservation. The half-second boundary helper could not bridge the roughly 2.06-second gap. The final locked admission correctly denied dispatch. Earlier logs also showed wall time moving backward. The host-level reason for clock shifts is unknown.

The broker now rechecks the scoped rolling window and latest upstream pause outside the quota lock. It waits only for near expirations, capped at 12 seconds and the remaining request deadline. The cap bounds extra queueing while allowing multiple short clock adjustments. The original locked quota, circuit, cooldown, deadline, approval, contract and two-attempt checks still decide dispatch. A competitor can still take the slot. Tests simulate that race, an insufficient deadline, a fresh full window and a near-expiry window. The original sustained-load test, its expected 122 originals, 183 dispatches and 61 recoveries, and the quota settings were unchanged. The extra wait can increase latency under contention.

## Paired root causes for every B5 miss

The local comparison includes a row for every original miss and every mock invocation. The original 211 misses consisted of 210 absent finalists and one deferred replay. All seven groups of 30 edit failures classified as INVALID_PARAMETER in the instrumented run. Six used HTTP 422 and the query spelling cases used HTTP 400. The visible contracts, input validation, classifier, mock implementation, pre-dispatch proposals and verified effects were compared. The old trace only records finalists, so absence there alone does not prove that no raw candidate ever existed.

|Category and failure|Original misses|Recovered now|Cause and disposition|
|---|---:|---:|---|
|Parameter, query spelling|30|30|Only the unknown-parameter branch previously considered aliases. Generic validation failures now allow a single missing required string query parameter with a unique hyphen/underscore spelling match. Collisions, unrelated keys and sensitive names are refused.|
|Parameter, nested envelope|30|0|The wrapper is undeclared. Its narrative description provides no structured source-to-target path or permission to discard the containing object. Require an explicit mapping.|
|Type, boxed integer|30|30|The previous array transformation worked in the opposite direction. A single exact integer can now be unboxed for a declared scalar measurement. Multiple values, booleans and out-of-range integers fail closed.|
|Type, literal with unit|30|30|Canonical integer parsing previously rejected any suffix. A separate operator now accepts only a canonical integer and the exact declared unit already present in the request. No rounding, unit conversion or scale inference.|
|Schema, missing unit|30|0|A fixed enum constrains valid values. The catalog hashes enum values and has no authorized unit insertion operator. The original structured state confirms the symbol, but the generic broker still requires explicit default permission and a safe value source before adding a missing field.|
|Schema, synonym|30|0|The operation prose describes alternatives. Hashed enum membership gives no machine-readable equivalence relation or canonical choice. No arbitrary substitution.|
|Graph, sibling alias|30|0|Sibling evidence is untrusted and cross-operation. No authorized glossary mapping or same-operation verified history exists. No promotion or prefix guessing.|
|Rate, bounded retry|1|1|A proposal existed. The upstream pause was still active at admission in the previous run. The added wait rechecks wall time. One separate mock-off run still deferred a retry.|
|Total|211|91|120 remain unresolved. No previously successful B0 or B5 recovery was lost.|

### Contract, policy and adapter boundaries

The OpenAPI importer projects only a measurement field name when structured operation metadata, a required integer, a closed body schema and a required singleton unit enum agree. No free-form rule parsing, persisted example values, business-specific conversion tables or scenario identifiers drive repair. The original schema validator checks the reconstructed request. These operators do not change general default handling. Existing stored contracts would need an authorized reimport to acquire the new projection. No existing catalog was modified.

The fixture grants auto-eligibility for the four supported actions. No policy relaxation was needed. B5 produced 150 eligible proposals and all reached a verified second dispatch. The confidence gate controls escalation. Zero historical support and scores below .65 explain why it did not suppress mock calls. Observed gate scores were .425 for the new query edits, .375 for the measurement edits and .42 for replay. Replay bypasses escalation. Lowering thresholds would not create the missing proposals. No threshold or weight changed.

The old evaluation adapter rejected any non-retry finalist. The worker now records the proposed wire request before history veto or dispatch. The evaluator compares it to the provisional allowed set separately from receipt and ledger verification, and rejects divergence on dispatch. The worker only receives public inputs and actual mock responses. Graph methods retain their original same-operation restrictions. The 60 untrusted history bundles were integrity checked only. Graph transfer effectiveness remains unmeasurable here.

## Before and after

Each method received the same 600 requests, including 270 recoverable and 330 abstention cases. Rates below use recoverable cases. Precision counts verified outcomes per second dispatch. Broker latency includes real backoff and local contention. Absolute timings across runs are not controlled speed comparisons.

|Method|Before|After|After precision|Mock calls before / after|Before p50 / p95 / p99 ms|After p50 / p95 / p99 ms|
|---|---:|---:|---:|---:|---|---|
|B0 deterministic|59|150|150/150|0 / 0|262.7 / 1973.7 / 2686.8|156.9 / 1611.8 / 2496.4|
|B1 exact memory|0|0|—|0 / 0|254.6 / 386.5 / 513.2|147.0 / 280.7 / 386.4|
|B2 structural|0|0|—|0 / 0|255.0 / 392.6 / 486.0|146.8 / 292.7 / 361.8|
|B3 Node2Vec|0|0|—|0 / 0|254.5 / 388.5 / 438.4|146.9 / 298.6 / 377.3|
|B4 hybrid retrieval|0|0|—|0 / 0|255.8 / 391.6 / 494.2|147.9 / 303.1 / 382.3|
|B5 fusion|59|150|150/150|240 / 240|288.8 / 1913.5 / 2650.9|175.7 / 1610.0 / 2438.2|
|B5 mock disabled|57|149|149/149|0 / 0|222.4 / 1961.6 / 2503.1|674.9 / 2649.3 / 3486.9|

B0 and B5 rose from 21.85% to 55.56%, a gain of 33.70 percentage points based on unrounded counts. Dispatch coverage rose from 59/600 to 150/600. The new Wilson 95% interval is 49.59–61.36% for recovery and 97.50–100% for precision. Template resampling gives 20–87.5% while all six family averages are identical. Related examples and reuse for debugging limit generalization claims.

All arms retained 330/330 behavioral abstentions, zero unsafe dispatches and zero false success claims. B1–B4 produced no dispatches, so their precision is undefined. All arms had zero memory reuse. False transfer is undefined. Retrieval Recall@1/5/10 and MRR remained zero for B1–B5 because lists were empty. The B0 single-proposal hit proxy rose from 60/270 to 150/270 at all three cutoffs, with MRR rising from .2222 to .5556. B5 preserved the deterministic path. There is no measured incremental graph benefit. The comparison JSON contains paired changes, raw counts, intervals, lookup latencies and category, family and template details.

## Mock escalation audit

The 240 original invocations were evenly distributed over the seven edit mechanisms and 30 out-of-range inputs. The built-in mock has no candidate generator for INVALID_PARAMETER. All 240 instrumented invocations returned zero candidates and each matched the mock-off wire trace. Ninety new successes were deterministic, 120 remained unsupported and 30 correctly abstained. These calls were unnecessary for this provider. B5 retained its original escalation settings for comparability. The mock-off control eliminated all 240 invocations. Its single difference was a deferred rate retry outside the escalated set. The audit does not establish how a real provider would behave.


## Verification and outstanding risks

- The sustained-load test passed three times, twice alone (128.12 and 125.15 seconds) and once in the full permitted suite. Each isolated cluster recorded 183 requests and 61 corrections. Migration checks passed.
- Backend unit and integration run including sustained load took 454.72 seconds. Of 417 collected tests, 413 passed, one optional archive test skipped and three were deliberately deselected. The Phase 16C.1 whole-corpus test and two independent-only unresolved-outcome parameters would reconstruct sealed scenarios. The remaining four Phase 16C.1 tests ran. Both graph variants then passed separately with only the hardcoded fixture path redirected in a disposable copy to the original read-only Phase 3 archive.
- The final focused run passed 27 tests including 19 remediation checks and the additional pre-dispatch scoring test. Six deployment unit tests and the frontend TypeScript check passed. Counts overlap.
- All 21 canaries passed. The first six-arm job stopped on a trace mismatch with an AttributeError logged in the pipeline for an HTTP 400 request during a backwards wall-clock step. The cause was not established. Its partial file was quarantined as interrupted-1.jsonl and contributes no scores. Added exception code-location diagnostics. A fresh run finished all 3,600 jobs with no pipeline errors. The 600-job mock-off control also completed with no pipeline errors. A transient error remains a monitoring concern.
- Five database write probes were blocked in each completed evaluation. Protected table counts were unchanged. No learned corrections were persisted. The broker and evaluator each enforced the two-call cap. The 600 calibration records and their public inputs, untrusted history and manifest passed the pinned input checks. Five frozen graph and memory artifacts matched the prior manifest. Sealed files were not rehashed. All eight temporary clusters were stopped and removed. The existing database and original calibration directory were left untouched.

### Reproducibility

The original metrics and selected configuration SHA-256 values remain 4aecfcebe45fb56686bfe9c848158c87cc84540d1ac4e95f3018dbdd326f4f99 and 30049131c3809531a040e3c9b1e7f922b10a7acce987c9c5173eb72a66adc7a4. New outputs remain local in out/phase16c2-remediation.

|File|SHA-256|
|---|---|
|baseline.jsonl (new six-arm run)|f7cbad6c7c81fdd308514be1cac780cedfd7582cbe2fa7ee83c4523c2a81f04c|
|control.jsonl|dcfc36ce7599a4d40a08f6e3bc32927f6586c8e182486f2ed01e583ee16c44cc|
|comparison.json|5339760ac5a2f5c923d5842a74dcf51ab0a756650e006d352825ad7a43c258ee|

From backend with the local offline evaluation environment, run `python -B -m app.evaluation.calibration.remediation ../out/scab-bench-v1 ../out/phase16c2 ../out/phase16c2-remediation` to verify both trace sets and reproduce the comparison. Two passes gave the identical digest. For fresh development runs use `bash scripts/phase16c2.sh` with PostgreSQL 16 and pgvector available. The wrapper passed syntax checking and its components ran separately. Real scheduling and random jitter can change outcomes.

### Readiness

The sustained-load regression is cleared in these runs. Keep independent validation on hold. The repaired methods still miss 120 eligible cases and the frozen retry-only probability estimate does not cover the new edits. Resolve the intermittent trace error if reproducible, establish a separate clean calibration source and decide how to handle unsupported contract metadata before measuring generalization. Do not use the original calibration set as independent evidence or promote the fitted probability to production. No 16C.3 evaluation was started.
