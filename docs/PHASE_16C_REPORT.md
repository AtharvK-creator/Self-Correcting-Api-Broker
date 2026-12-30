# Phase 16C — Independent validation and confidence calibration

**Checkpoint decision — blocked by overlap and missing correction labels.** The source was verified, audited and quarantined. Eligible coverage is 0/900. No independent performance estimate, fitted calibration or Phase 16D clearance is available. Keep the existing production strategy and safety settings.

## 1. Validation dataset audit

Read dev.jsonl in binary read-only mode. All 900 lines parsed, had distinct task identifiers and declared the dev split. The source SHA-256 matched before and after processing. The shared Phase 16A projection enforces the same size, schema, domain and fault checks. Its original development entry point continues to reject dev rows.

| Domain | Inspected | Accepted before quarantine | No fault plan | Eligible |
|---|---:|---:|---:|---:|
| CRUD |252|207|45|0|
| Files |216|180|36|0|
| Retrieval |216|180|36|0|
| Scheduling |216|180|36|0|
| Total |900|747|153|0|

There were 603 single-fault and 144 double-fault tasks. Primary family counts were 153 each for clean, timeout, rate limit and schema drift, and 144 each for authorization and adversarial error. No malformed or unsupported fault plans were rejected. The 153 clean tasks are incompatible with the failure adapter. The 747 others describe tool faults. The 900 tasks supply agent goals or state predicates without a uniquely specified broker wire request, expected repair and independently verifiable corrected response. Insufficient wire-level labels affect all 900, including clean tasks. These exclusions intersect.

## 2. Leakage checks

Compared all 900 tasks to the 6,000 training tasks, including clean tasks for source comparisons. Only train.jsonl and dev.jsonl were used. No reserved contracts or testing data entered the analysis.

| Key | Distinct within validation | Validation rows matching training |
|---|---:|---:|
| Original task ID |900|0|
| Canonical JSON |900|0|
| Content without ID, split and seed |900|0|
| Literal instruction |663|317|
| Instruction with IDs, numbers and split tags normalized within domain |239|892|
| Phase 16A projection, fault-bearing only |135|747|
| Phase 16A structural signature, fault-bearing only |45|747|
| Domain, toolset, complete schemas, difficulty, fault plan and budget |441|900|
| Same plus normalized goal operators, tools and paths |486|900|
| Goal signature plus domain and fault plan |54|900|

There were zero exact source duplicates. Among the 747 projected rows, 612 repeated an earlier projection and 702 repeated a structural signature. The semantic check approximates intent through structured predicates and ignores literal business values. It does not assert semantic equivalence of arbitrary instructions. Even the eight lexically different rows matched complete plan and goal templates. Every fault-bearing row also independently matched training through the original projection. A random grouped split inside dev cannot remove this prior exposure.

The local lineage.jsonl retains all original IDs, source checksum and line, overlap keys, within-split duplicate flags, plan and budget digests, fault sequence, adapter result and quarantine disposition. Literal variations remain recoverable from the unchanged original file. No task was promoted or counted more than once.

## 3. Frozen baseline validation

Reviewed the 16A, 16B and 16B.1 reports, artifacts, ranking, confidence and recovery code. The parent is codex/phase16b-1-verified at 4bfe16f. Verified both learning artifact manifests. The pre-experiment baseline is recorded in frozen.json. The evaluation harness subsequently gained a separate development-only paired mode.

| Method | Eligible baseline | Calibration | Independent before/after |
|---|---:|---:|---|
| B0 deterministic |0|0|Unavailable|
| B1 exact memory |0|0|Unavailable|
| B2 structural |0|0|Unavailable|
| B3 Node2Vec |0|0|Unavailable|
| B4 hybrid |0|0|Unavailable|
| B5 experimental |0|0|Unavailable|

No validation records were executed, entered memory, updated a graph or trained embeddings. No held-out outcome was consumed. The existing development harness permits writes to disposable development databases and must not be used directly for validation. A future frozen runner must block graph and learning writes and check their counts before and after each run.

## 4. Confidence calibration methodology

Frozen overall threshold .65 and minimum two verified observations of the same correction. The existing ranking weights are graph .30, history .25, schema .20, failure match .15 and provenance .10. Default risk subtraction is .05 with zero for retry and rename. The adjacent-pattern vector lookup uses .80. B5 corroboration uses .50 minimum support and .65 combined confidence. The model gate checks score and evidence before optional escalation. No independent numeric abstention threshold replaces mandatory policy, schema, safety or idempotency checks.

No parameter search was performed. For a replacement source, exclude training matches and group remaining templates and tool families before viewing outcomes. Separate calibration from final evaluation. On calibration only, compare the frozen policy against changes to those weights, penalties, similarity, evidence, abstention and escalation gates. Preserve hard boundaries. Define any fitted probability as the chance that the selected eligible edit yields a verified save on the single allowed retry. Use grouped out-of-fold predictions for calibration diagnostics, freeze the selection and score the untouched independent groups once. Report the paired baseline and uncertainty by group. No development results below selected a threshold.

## 5. Before and after calibration

There is no after-calibration configuration. Validation recovery, correction precision, correct abstention, false recovery, unsafe automatic corrections, Recall@1/5/10, MRR, false transfer, reuse, escalation, latency P50/P95/P99, per-category outcomes and confidence intervals are undefined for every arm. The denominator is zero. Neither a zero error rate nor perfect safety can be inferred.

## 6. Mock escalation investigation on development data

Replayed the original 820 Phase 16B.1 development probes twice through B5, with and without mock fallback, in 1,640 authenticated broker executions. Used separate scopes, identical frozen retrieval artifacts, alternating arm order by anchor, mock upstreams and disposable PostgreSQL. Checked rankings, mock flags, receipts, targets and the two-attempt bound. No request payload sequence or final status changed. The enabled run reproduced the 450 broker-reported invocations. Observed incremental saves were 0/450, with 360 solved in both runs and 90 solved in neither. Turning off fallback avoided 450/450 invocations on this sample. Both runs recovered 455/455 designated recoverable cases. This is evidence about this mock and development set only.

| Development cohort | Invocations | Both solved | Neither solved | Fallback-only wins |
|---|---:|---:|---:|---:|
| Original |250/500|200|50|0|
| Fresh |200/320|160|40|0|

Invocations by category were 95 renames, 70 integer conversions, 45 each nested, boolean and UTC, 20 each array, date and default, 25 each missing optional and schema, and 20 each invalid array and invalid date. Of 175 corroborated reuses, 150 still invoked the mock. The other 25 were transient replays already excluded by the broker. No call avoidance can be attributed to memory here.

The harness freezes history reads. The broker therefore sees zero historical successes before the evidence gate, even when an eligible contract correction exists. B5 corroboration occurs later. The development evidence supports investigating a bypass for a unique safety-approved deterministic repair with independent contract support. The 90 unsolved calls need separate analysis. No bypass or reduced evidence requirement was deployed.

| Broker latency for 450 matched requests | P50 ms | P95 ms | P99 ms |
|---|---:|---:|---:|
| Mock enabled |279.76|470.06|542.85|
| Disabled |240.85|396.15|445.04|
| Per-request enabled minus disabled |43.07|172.27|275.43|

Nearest-rank wall times include local contention, model bookkeeping and SQL. They do not measure provider inference latency in isolation.

## 7. Graph contribution on prior development probes

B0 solved 455 cases. B2, B3 and B4 had zero exclusive wins. B5 preserved those 455 wins. Operation-local ranking permitted zero cross-operation reuses. On the ten cold operations B2–B4 each recovered 0/90 eligible cases and B5 recovered 90/90 through fallback. There is no independent evidence of transferable graph benefit. An unsuccessful reused edit includes pending replies and false acknowledgements and does not prove the transformation itself wrong.

## 8. Reliability and coverage

A validation reliability diagram has no plottable bins. The existing proposal scores are heuristic confidence values, not success probabilities. No Brier score, ECE or probability reliability curve was computed.

Descriptive development-only score diagram for B5 dispatched edits, each block approximately five percentage points of verified saves.

```
Score   Verified / dispatched    Observed fraction
0.70      95 / 95                ####################  100.0%
0.90     360 / 410               ##################     87.8%
none       0 / 315 requests      abstained, no dispatched edit
```

At the observed .90 score alone, precision was 360/410 and dispatch coverage 410/820. Including .70 yielded 455/505 and 505/820. The score groups reflect different action types. This retrospective description is not a calibration sweep.

## 9. Comparative table from the frozen Phase 16B.1 development logs

| Arm | Wins /455 | Lost vs B0 | Precision | Abstain /365 | Failed reuse / reuse | P50/P95/P99 ms |
|---|---:|---:|---:|---:|---:|---|
| B0 |455|0|455/505|315|—|204.0 / 1346.9 / 1450.0|
| B1 |175|280|175/175|365|0/175|165.9 / 360.5 / 2326.8|
| B2 |268|187|268/285|348|17/285|180.1 / 1286.1 / 1408.4|
| B3 |197|258|197/214|348|17/214|174.6 / 1278.8 / 1395.6|
| B4 |272|183|272/289|348|17/289|172.9 / 1270.3 / 1392.3|
| B5 |455|0|455/505|315|0/175|221.1 / 1329.2 / 1499.9|

Detailed historical ranking, confidence intervals and categories remain in out/phase16b1/comparison.json. Neither table is independent validation.

## 10. Regression checks

Full pre-change backend suite with sustained workload and PostgreSQL/pgvector passed 379 tests in 309.40 seconds. One optional external archive fixture was skipped. Migration integrity passed. After the evaluation-only changes, 44 focused Phase 16 tests passed including four new checks for split isolation, source digest enforcement, overlap and empty metrics. Six deployment checks passed. Repeated the source audit and paired scoring with byte-identical outputs. Disposable clusters were stopped.

## 11. Artifact integrity

SHA-256 digests, with new outputs local under out/phase16c and excluded from Git.

- dev.jsonl a5a2b49b28c66f01bdbac37966c00cca9c6a1027a6d4b5b3a8c1d1d359db27e3
- train.jsonl 70c1f33b4fa215d71a72fa2b6b2f7be2575088197fc49283cf4799e80b798eed
- frozen.json 509eec464ff244c4a94a9cf86301ffaaed08971df7ff0fe4e7f81b6fcbc8920d
- 16B.1 embedding d670b6f865f2efd18137082781b17ba4faaadf912c578df570d0e3859ec70e66
- 16B.1 positive evidence 355fd5773007715a75274e205482e92b1384564a588d83a7ed01feaa06036723
- audit.json 1abcf6f14add30fd505d682a14a57adec28ef250b703cbc73200ff2ddbb2ffcf
- lineage.jsonl c1130ce3a965ef70f55415b16632f2eb3bf9ebb1ab67f09572e0c5be6f12e07e
- dev/mock_pairs.jsonl 657b703097cba72c4064934311ce2759aabc936697c06ad2e3ea3d780697ce33
- development.json 79a7dfa548f254adb3a49745186d99854924a5d4eafe82a2a3fb8d07d84e0438

To reproduce the development control, use a fresh isolated migrated broker_test database and the Phase 16B.1 offline environment. Copy its anchors, eligible and evidence TSVs, positive records and node2vec-v1 files into the new dev output subdirectory. Run the learning experiment module with that subdirectory and probe --expanded --development-ablation, SCAP_B5_MOCK=1 and LLM_ENABLED=false. The validation module takes the source folder and the new output directory containing the frozen manifest and dev subdirectory. It checks fixed input hashes and refuses an unexpected inventory.

## 12. Remaining limitations

Literal differences in user instructions and initial state do not provide independent repair templates. A tool task can allow multiple sequences of valid calls. No invented REST mapping, mock response, expected fix or label was used to turn such a task into a broker success. The audit is specific to the supplied source hashes. A new source requires provenance and eligibility review.

## 13. Phase 16D readiness

**Hold.** Supply separate calibration and independent validation candidates with unseen fault templates, original requests, active contracts, observable failures, permitted actions or explicit abstentions and independently checkable results. Keep the testing split and reserved families sealed. Production behavior and the existing database remain unchanged. No paid provider, external deployment, embedding training or model tuning occurred.
