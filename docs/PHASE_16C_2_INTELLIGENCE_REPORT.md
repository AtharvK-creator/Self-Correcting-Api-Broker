# Phase 16C.2 continued remediation and clean calibration freeze

**Checkpoint scope** — development only, based on f4c9948. No fresh calibration fit or Phase 16C.3 execution. The original 600 cases are development evidence. Labels are provisional and machine-checked. No human review was conducted. The 400 independent scenarios, 126-case review file, reserved families and final test data stayed sealed. No production database, actual model provider, external deployment, embedding retraining or GraphSAGE work was involved.

## What the 120 misses establish

The previous comparison digest was verified and all 211 prior miss rows and 240 escalation records reviewed by group. Its 91 newly successful requests left four groups of 30 misses each. The public request, structured metadata, and authorized history were compared against what the registry actually retains. The original files and labels were left unchanged.

|Failure group|Why it still abstains on development|New capability when justified|
|---|---|---|
|Nested envelopes|The source container is undeclared. An operation description mentions a legacy envelope but supplies no machine-readable path binding. Dropping siblings or interpreting an arbitrary wrapper would change intent.|A declared move from an exclusive source chain to an unoccupied required destination can create missing intermediate objects. The source cannot be another declared root.|
|Missing units|A fixed symbol limits accepted values. It does not establish the caller's input scale or grant permission to insert a missing field.|An explicit default can supply the exact unit for a declared metric. A separate conversion rule accepts existing units of the same dimension, with exact integer arithmetic and no rounding.|
|Enum synonyms|The narrative permits two alternatives. The schema has no canonical mapping. Even semantically equivalent strings need explicit selection authority.|An alias must resolve to one declared enum member also in the operator's public vocabulary. Missing, malformed, conflicting or unapproved mappings yield no proposal.|
|Sibling aliases|All 180 observations for the 60 graph cases are untrusted. Context and lifecycle vary. There is no grant, qualifying ledger receipt or verified common glossary for the target.|An offline experiment tests scoped reuse of a verified edge under an explicit source grant. It does not authorize graph edits in production.|

The first three groups identify implementation gaps for **richer contracts**. The old 120 cases also have evidence gaps. The new operators do not manufacture the missing information. The 120 cases remain in the denominator. Ambiguous operations, security-sensitive names, undeclared siblings, incompatible dimensions, non-integral conversions and conflicting destinations fail closed. Existing registered versions acquire new metadata only through a future authorized import.

### Contract interface

Use one operation-level `x-scap-repair` object. Its `path` is a list of one to six field names. Supported rule shapes follow.

|Operator|Additional arguments|Limits|
|---|---|---|
|move|from as a path list|Closed JSON objects, one scalar, no overwrite or sibling loss|
|enum_alias|from and to as public string symbols|Hashed comparison with a separately configured public_repair_symbols tuple, empty by default|
|unit_default|unit as a supported symbol|Missing unit only, structured x-state metric and unit must agree with the required singleton enum|
|convert_unit|unit as the destination symbol|Existing source unit, exact factors within length, mass or time, JSON-safe integers and schema range checks|

The registry stores hashed symbols and path metadata. Persisted proposals store only the operator and path. The executor reconstructs values from the active contract and original wire data. Existing safety, policy, scope, idempotence, quota, revalidation, two-dispatch budget and verified-only learning rules remain in the execution path. Synthetic integration tests exercised all four through real local OpenAPI import and ASGI broker execution, using separate fixtures from the fresh dataset.

## Provider behavior and interruption investigation

The earlier mock only recognized unknown-parameter renames and selected transient failures. All 240 requests to it in the previous run were INVALID_PARAMETER. It returned zero candidates. The new offline fixture proposes only a unique structural spelling alias from public field names and required schema fields. It never receives judge data. Separate modes model malformed output, abstention and timeout. Their integration tests check that a safe deterministic fallback still runs, with a single correction. The opt-in skip_redundant_mock switch was enabled in the experimental worker only. It suppresses the mock when a contract-invalid original already has a deterministic, safety-passed, auto-eligible candidate independent of related cases. Real providers remain disabled in the experiments.

The old interrupted HTTP 400 benchmark recorded an AttributeError without a traceback. A backwards clock adjustment coincided with it. That exact exception did not recur in the two complete comparisons. The original exception site remains unknown. Worker diagnostics now capture source locations without payloads or exception text.

A separate, reproducible trace inconsistency was found. In the first broad regression run the outage fallback asserted a missing invocation flag even though the fixture raised TimeoutError. Its disposable audit recorded the upstream result at 08:24:44.744290 UTC and a subsequent retry deferral at 08:24:44.105572 UTC. With zero Retry-After, subtracting a negative age invented a 0.639-second hold. The deferral response then omitted the already executed model call. The broker now records invocation before the provider call and propagates that fact through deferral and caught pipeline errors. It calculates a Retry-After hold only for positive delays. Clock reversal tests preserve positive holds, circuit protection and quota checks. This explains a possible trace mismatch, without proving the historical AttributeError had the same cause.

## Development replays

Two separate rounds each used 21 mechanism canaries, 3,600 broker jobs (600 per arm) and 600 B5 mock-off controls. The confirmation round followed the timing and reporting fix. Parent-side receipt, ledger, elapsed-time and exact wire checks were replayed offline. All 600 jobs per arm had the same final status as at f4c9948 in the confirmation round. The first round also recovered 150/270 for B0 and B5. Frozen input checks, matching graph and memory digests, five deliberate blocked write probes per cluster, unchanged protected tables and zero pipeline errors were required. Each trial used a unique identity and scope with no online learning. The original database and old traces were untouched.

|Arm|Previous wins|Final wins / 270|Precision|Final mock calls / 600|p50 / p95 / p99 broker ms|
|---|---:|---:|---:|---:|---|
|B0 deterministic|150|150|150/150|0|161.0 / 1538.7 / 2479.7|
|B1 exact history|0|0|undefined|0|154.3 / 236.7 / 292.6|
|B2 structural|0|0|undefined|0|153.7 / 240.0 / 303.6|
|B3 Node2Vec|0|0|undefined|0|152.6 / 242.6 / 302.5|
|B4 hybrid retrieval|0|0|undefined|0|154.1 / 241.1 / 299.0|
|B5 fusion|150|150|150/150|150|179.9 / 1501.1 / 2468.5|

- B0 and B5 recovered **55.56%** of eligible requests (Wilson 95% interval 49.59–61.36%). The four history-required arms were 0/270 (0–1.40%). B5 precision was 100% (97.50–100%). B0 and B5 covered 150/600 requests. All 30 bounded retries and 30 connection recoveries succeeded alongside 90 edits.
- Each arm abstained correctly on 330/330 (98.85–100%). This measures behavior, including withheld retries for unresolved effects. There were no false claims or unsafe corrections. Unsafe dispatch was 0/150 (0–2.50%) for each executing arm. There was no dispatch denominator for B1–B4.
- All arms generated a pre-dispatch finalist for 150/600 (25%, 21.70–28.62%), or 150/270 eligible cases. This is measured before retrieval veto. It excludes rejected raw suggestions.
- B5 calls fell from 240/600 to **150/600**, down 37.5% in count. The 90 avoided calls correspond to the three successful deterministic edit groups. The remaining calls were the four unresolved groups and 30 overflow cases. All 150 yielded zero candidates. B5 mock-off achieved identical wire requests and recoveries. There is no demonstrated benefit from these remaining invocations. This does not predict a real provider's value.
- The final B5 latency intervals were 172.0–186.3, 1471.1–1501.1 and 2444.5–2515.6 ms respectively, using 2,000 seeded whole-family bootstrap draws. Diagnostics include all methods, lookup time, counts, category results and intervals. Real backoff, concurrent local loads and only six families limit inference. The raw case intervals do not capture dependence between templates.

### Graph retrieval

The combined eligible and evidence edge lists contained 106,476 nodes, 110,480 undirected edges, 654 components, a largest component of 28,774 nodes and zero isolated vertices among listed endpoints. The source builder removes isolates. There were 325 verified discovery records for 35 operation keys. **None of the 60 replay operation keys matched.** B1 cannot match an operation-plus-feature key. B2–B4 have empty operation-specific pools before any ranking. Each requires its top historical recipe to agree with the broker finalist. B5 can dispatch without history. This makes the zero result principally an eligibility and evidence finding, not a controlled comparison of index quality.

The offline nearest-neighbor diagnostic ignored operation boundaries for inspection only. Of 600 cases, 345 had any known feature vector (57.50%, 53.51–61.40%). All 345 nearest foreign neighbors shared exactly one feature, the HTTP status. None shared the error, body shape or field-set feature. Top cosine was 0.971–0.990, so thresholds .50, .70, .80 and .90 all retained the same 345 foreign neighbors. Only 60 matched even the local finalist's action and changes. Agreement alone cannot certify a correct transfer. No foreign candidate reached execution.

Production-compatible retrieval coverage on this benchmark was 0/600 (0–0.64%). Incremental B5 wins over B0 were 0/270 (0–1.40%). No transfer was attempted, leaving the main false-transfer rate undefined. Lowering the similarity threshold cannot supply missing authorization or history.

**Separate experimental transfer probes.** A disposable, offline evidence graph links a legacy source field to a target through a verified discovery operation. It requires an initial 422, exactly one matching ledger effect and receipt, identical schema digest, method, revision, meaning, glossary, application, environment, API and principal, an explicit source grant and eligible target policy. Target validation rejects ambiguous matches and reruns contract and safety checks. Six synthetic alias pairs were absent from the spelling-based deterministic and provider paths. All six held-out sibling probes recovered (6/6, 60.97–100%). False transfers were 0/6 (0–39.03%). All 66 incompatible or unauthorized controls were blocked (94.50–100%). Overall proposal coverage was 6/72 (3.88–17.01%). These are component results from controlled service fixtures, separate from the B0–B5 broker results. No live cross-operation reuse was enabled.

## Fresh calibration freeze

The new local package is `out/scab-clean-calibration-v2`. The build authored a valid intended command first, then independently introduced a fault. It uses 12 new synthetic API families, 36 commands, 144 distinct operation contracts and 16 mechanisms repeated across commands. The 576 cases comprise 216 edits, 36 bounded replays and 324 abstentions. They include structured envelope, enum, physical dimension and timing contracts. The generator and verifier contain no calls to recovery or model code. The ground truth and public projections are separate. Verification challenges the canonical request, first failure, receipt, duplicate effects, early retries and extra calls. The manifest records a public vocabulary for a future experiment. No execution or fit used these cases.

The leakage audit covers the normalized development inventory including 94,385 operations, 2,860 contracts, 607 dependencies, 135 failure records, 3,098 schema instances and 148 derived cases. It checks earlier component, pilot, resilience and inventory fixtures, Phase 16B and 16B.1 discovery/probe projections, 1,640 development mock pairs, the retired 600 cases, 180 untrusted observations and three sets of 4,200 retired-split replay traces. A second pass checked the confirmation traces and fixture namespaces across 46 source files. No projected exact, structural, edit-pattern, route, family, template or high-token-similarity collision was flagged. Maximum development token Jaccard was 0.17647 against a 0.80 review threshold. No case was removed.

This is a synthetic, grouped design. It reuses broad repair concepts. The manifest records 560 repeated template memberships, 432 repeated contract memberships, 72 repeat named shapes and 36 repeated edit signatures internally. There are 16 mechanism groups, not 576 independent mechanisms. Use grouped evaluation and report family and mechanism sensitivity. The screen checks available development projections and fixture literals. It cannot establish semantic independence from every possible request or overlap with sealed data. New ground truth remains provisional. The package has no operational authorization role.

|Read-only artifact|SHA-256|
|---|---|
|cases.jsonl|bdac754075d8154e24029ad4dde3411e64015c8de971f23318bcfac964cc8839|
|public.jsonl|e21e8ce356910cc349c9854ef5a7f3cfd4fd70a64844b490862c703517a2303a|
|manifest.json|d3358b506a340a6bfddbdf7489f182a20917b967ce6ec8f146c58e3b40721c03|

## Regression results and reproducibility

The first regression pass recorded 428 passes, one outage-fallback failure and three sealed-data exclusions. A targeted rerun passed even before the reporting fix. The database audit isolated the timing interaction described above. Following the reporting fix, a broader pass yielded 434 passes. The final run after the zero-delay fix passed **437 tests in 340.04 seconds** with no failures or skips. The three exclusions were the Phase 16C.1 whole-corpus test and the queued-commit and broken-stream parameters, which reconstruct sealed examples. The optional Phase 3 graph archive ran through a fixture-path substitution only in disposable test copies. The unchanged sustained workload ran in all three suites. Migration verification, 41 overlapping focused unit tests, eight targeted integration tests, six deployment checks and frontend TypeScript checking passed. All eleven temporary PostgreSQL clusters were stopped and removed.

The frozen original calibration results, selected configuration and prior comparison hashes remained unchanged. Repeated final scoring produced the same digest. Evidence is local under out/phase16c2-intelligence-confirm. The untracked generated datasets and traces stay outside source control.

|Confirmation artifact|SHA-256|
|---|---|
|baseline.jsonl|d0dce76adbb3a415869935d7bf5990c74bd3e5e49c3632935a34b7c4e1f40d3c|
|control.jsonl|c83f15f5089394d5ac9edae0e94cdd95e0243106b27bc927b5354a2a1f296563|
|diagnostics.json|c4a53e56f25cd35d9ccb8e70a53d30d6a6d35e20fc265923ae0013beeafd1f0d|

From backend in the existing offline Linux environment, use the following checks. Neither runs confidence calibration.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m app.evaluation.calibration.diagnostics ../out
python -B -m app.evaluation.calibration.verify_freeze ..
```

The update to scripts/phase16c2.sh was syntax checked. Its component commands ran separately. It still uses only the retired development split. The build-only fresh module takes the repository root and a nonexistent output directory. The verifier pins the original manifest and the development adapter rejects unfamiliar hashes.

## Readiness and stop point

The clean package is frozen for future use. A new execution adapter must implement the v2 service and isolation contract before using it. The existing v1 adapter is deliberately restricted to retired data. Before any future evaluation, predeclare the probability target, grouped fitting procedure and deployment settings, particularly the public vocabulary. Keep operator-approved graph evidence and independent judgments separate from calibration. The remaining 120 development misses, absence of benchmark graph support and unlocalized historical AttributeError constrain readiness. No fresh confidence calibration, independent validation, production promotion or human approval occurred.
