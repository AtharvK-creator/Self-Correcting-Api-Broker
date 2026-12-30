# SCAB 2.0 accelerated engineering completion

**Checkpoint for a future evaluation decision.** The local implementation and development benchmark are complete. Phase 16D remains sealed. No production promotion, paid API use, live upstream execution or cloud deployment occurred. Additional service expenditure was ₹0. The active worktree and development database were left in place.

Engineering commit `e9485dcf5ae50433f49bddecc51bd35876121784` descends from `f9ea916`. The local branch `codex/accelerated-completion` adds this report and the measured artifacts. Original Phase 16C.3 outcomes remain unchanged. The new study uses different commands, explicit contracts and purpose-built history. Its percentages cannot measure an improvement on the original independent split.

## What changed

**Deadline correctness.** Previously the sleep bound could be respected yet the corrected response could arrive outside the allowed recovery window. The broker now records the start of the original transport with a monotonic clock and clamps automatic recovery to the earlier of the request deadline or five seconds after that start. Processing, waiting, quota contention and correction I/O consume the same budget. A response must arrive strictly before expiry. The existing overall request deadline still governs an ordinary original call. An explicitly approved request has its own bounded execution window.

The broker refuses a wait that cannot fit, checks before transport and rechecks after return, including a suppressed timeout cancellation. A late response after transport entry is treated as uncertain and cannot supply positive recovery evidence. A pre-dispatch expiration and an uncertain remote write have different attempt accounting. Tests cover 4.999, 5.000 and 5.001 seconds, interruption, swallowed cancellation, tighter deadlines, original and corrected late commits, reconciliation status, duplicate correlation and empty recovery memory. This verifies the mechanism with fixtures. The original independent cases were not replayed.

**Contract interpretation.** Traversal now handles nested records and arrays, local schema references, a bounded subset of object allOf intersections, dependentRequired and explicit x-scap-aliases. Aliases are hashed and restricted to safe fields, closed objects, unique required targets and unchanged scalar values. Array repairs must identify a single valid change on the current wire. Stored recipes use a structural array marker without persisting values or indices. The original schema validates the final request. Conflicting intersections, ambiguous branches, unsupported sibling constraints, competing edits, missing values, lossy conversions and protected paths fail closed. Existing explicit envelope moves, dimension-checked units, public enum mappings, boolean and singleton rules remain in force. No free-text business rule inference was enabled.

**Graph and memory.** A new experiment-only extension supplies a candidate when the broker has no deterministic finalist. The default runtime supplies none. A local source simulator executes two distinct corrected requests per family. Only matching receipts and one ledger effect per request qualify. The final implementation groups receipts by observed error and structural feature signature. Repeated identical effects cannot establish two observations. Exact reuse requires the same operation and features. Transfer also requires a trusted origin grant, matching application, environment, principal, API, version, vocabulary, parameter role, target and typed schema. The active contract, retirement list, policy, safety and dispatch checks still apply. The scope catalog is synthetic and trusted by the isolated worker. This does not authorize cross-tenant or automatic cross-operation writes in production.

B2 scores structural overlap. B3 compares the means of available frozen Node2Vec feature vectors with a 0.80 similarity threshold. B4 combines structural and cosine similarity. B5 retains deterministic candidates and can use qualifying history on gaps. Ambiguous evidence is rejected. The source operations supply a single matching recipe in successful probes, so this study cannot establish ranking superiority or the quality of embeddings on novel competing candidates. No persistent graph updates, model training or changes to the original positive store occurred.

## Study design

The [inventory](../backend/app/evaluation/accelerated/inventory.py) defines 20 synthetic families and 25 mechanisms per family. A valid command is authored before corruption. The evaluator holds the permitted wire separately. An independent mock implementation checks each original failure, then each permitted correction or expected service rejection. The labels are provisional machine labels, with no human attestation. The trusted discovery catalog shares the intended vocabulary of the transfer fixtures, while discovery requests use distinct quantities and independent receipts. This deliberately tests evidence reuse in a controlled setting.

Each arm received 500 commands including 300 edit cases, 40 retries and 160 abstentions. The edit denominator deliberately includes 20 concurrent revision conflicts in which a valid edit is rejected upstream. Label eligibility means a permitted correction exists, without guaranteeing service acceptance. The broker worker received the public contract, request, scheduling controls and actual simulator responses. The evaluator verified exact wire, timing, receipt and single-effect ledger. All arms used fresh job scopes, rotated ordering, identical original inputs and disabled providers. Five database write barriers protected graph and memory tables. Every judgment was checked again by simulator replay. No Phase 16D or independent validation answers were used.

## Results

| Strategy | Verified / 340 | Command repairs / 300 | Retries / 40 | Precision | Candidates / 500 | Calls | P50 / P95 / P99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| B0 deterministic | 260 (76.47%) | 220 | 40 | 260/280 (92.86%) | 280 | 780 | 393 / 1541 / 1804 |
| B1 exact | 20 (5.88%) | 20 | 0 | 20/20 | 300 | 520 | 297 / 477 / 598 |
| B2 structural | 40 (11.76%) | 40 | 0 | 40/40 | 320 | 540 | 300 / 509 / 619 |
| B3 Node2Vec | 40 (11.76%) | 40 | 0 | 40/40 | 320 | 540 | 298 / 505 / 609 |
| B4 hybrid | 40 (11.76%) | 40 | 0 | 40/40 | 320 | 540 | 297 / 508 / 621 |
| B5 fusion | 300 (88.24%) | 260 | 40 | 300/320 (93.75%) | 320 | 820 | 430 / 1561 / 1769 |

**B5 added 40 paired wins with zero losses against B0.** Twenty came from exact reuse and 20 were exclusive to authorized sibling transfer. The total gain was 11.76 percentage points across recoverables, of which 5.88 points came from cross-operation transfer. Actual command repair rose from 73.33% to 86.67% within this study. B2–B4 also gained the 20 transfers, but retrieval-only selection vetoed unrelated deterministic proposals. The extra 20 sibling wins over exact memory did not require Node2Vec. B3 cannot claim an advantage on these data.

Candidates count safety-passed finalists before the retrieval veto. B0 covered 280/340 recoverables and B5 covered 320/340. Precision counts verified wins per second dispatch, including retries. B1–B4 are highly selective, so their perfect observed precision coexists with low recovery. Every arm correctly abstained on 160/160 required abstentions. Across the final 3,000 jobs there were 3,740 upstream calls, no third attempts, zero duplicate ledger effects, zero false claims, zero unsafe corrections and zero provider invocations. B2–B5 each made 0 incorrect transfers in 20 attempts. The 95% Wilson upper bound is 16.11% per arm. B0 and B1 made no cross-operation transfers.

The Wilson 95% interval for B5 recovery is 84.38–91.24%. Repeated mechanisms limit inference. Resampling whole templates 5,000 times yields 70.59–100%. Whole-family resampling is degenerate because the same mechanism mix recurs in every family. These cases do not approximate production prevalence.

![Development recovery](accelerated/charts/recovery.png)

### Remaining misses and confidence

- Twenty legacy decimal strings have exact integer intent documented only in prose. The canonical integer converter refuses that representation. A future structured, lossless declaration would need separate review.
- Twenty otherwise valid integer edits encountered HTTP 409 due to a concurrent revision change. The broker stopped after the second request. It never invented a new revision or reported success.
- B0 also lacked the 40 history-supported mappings. In the transfer experiment, ungranted and role-mismatched operations were deliberately blocked. Broader semantic matching, heterogeneous field types, multiple competing histories and real authorization integration remain unproven.
- Verified support for a matched pattern contributes a bounded heuristic of (distinct successes + 1)/(distinct successes + 2), capped at 0.90. This is a ranking signal. It does not account for selection bias or failed histories. Each supported pattern here had two distinct receipts. Mock and external escalation were disabled, so there is no measured live-provider savings estimate. No probability gate, fitted weight or threshold was changed. No new calibration split was used. A future probability claim requires a separately frozen calibration partition. At the same heuristic 0.90, integer normalization verified 20/40 and contract transformation 180/180, which illustrates why the score cannot be interpreted as a probability.

### Replication and resources

The first complete development pass and a repeat after replacing reconstructed feature signatures with recorded failure features matched on all 3,000 paired jobs for calls, outcomes, wins, abstention, safety, duplicate effects, transfers, reused records and terminal status. This is a repeat of the same study, not 6,000 independent samples. The final trace is under out/accelerated-development-DTGoJw1M. The initial pass remains in out/accelerated-development-Rv0rOTYB. Both used the same 500 commands. The final inventory digest is `acc8a09121ad03266a11fac8fb6a209f370e790a59472d060b36560b8094f194`.

[GNU time measurements](accelerated/resources.txt) for the final evaluation command were 141.65 seconds elapsed, 122.14 user CPU seconds, 18.08 system CPU seconds, 98% CPU and 258,796 KiB peak resident memory. This covers the timed Python command and child accounting, excluding PostgreSQL server memory, cluster setup and frontend build. The first pass took 92.44 seconds. Host scheduling, concurrent jobs, local database speed and backoff affect these observations. The latency table uses the last pass and includes actual waits. No controlled speedup is claimed.

## Regression and deployment checks

- 484 backend and integration tests passed in 322.22 seconds. This includes the two-minute sustained test with 122 requests, 183 dispatches, 61 recoveries and no uncertain outcomes. Three Phase 16C.1 cases that reconstruct the independent corpus or specific validation fixtures were deliberately deselected. The existing Phase 3 graph archive was referenced by its local path in the disposable copy.
- After tightening the evidence signature, 37 overlapping focused cases passed in 3.04 seconds, covering graph scope, contract traversal, evaluation boundaries and deadline behavior. The full suite preceded that last experiment-only change. The disposable migration check passed.
- Six deployment tests passed. Frontend TypeScript and an isolated Next.js production build passed, including 18 generated static pages. The existing Phase 11 headless Chrome smoke check completed its simulated administrative, mobile and viewer flows with the expected mocked writes. Only a loopback preview was used.
- Temporary PostgreSQL clusters were isolated and stopped. Original data and checkpoints were preserved. Stopped test files and the isolated frontend build were retained in accordance with the no-destructive-operations request. The local build folder contains a junction to the existing frontend dependencies.

## Reproducible demonstration

From the backend directory on a local Linux or WSL environment with the project's Python environment active, PostgreSQL 16 with pgvector on PATH, GNU time and the existing out/phase16b1 artifacts available, run the following. The launcher creates a new marked loopback database and stops it on exit. It requires a non-root user. The local run used the installed Ubuntu virtual environment and its cached compatibility modules.

```bash
bash scripts/accelerated.sh demo
bash scripts/accelerated.sh development
```

The demo ran 24 jobs. B0 and B5 corrected a numeric string. All arms abstained on a conflicting alias. B1 and B5 reused independently verified same-operation history. B5 also transferred an authorized sibling recipe where B0 abstained from editing. The memory used here is a read-only experimental store backed by local discovery receipts. It does not train the development database.

For offline analysis, replace RUN_DIRECTORY with the development output path printed by the launcher. Use a fresh output directory for a new comparison.

```bash
python -m app.evaluation.accelerated.score RUN_DIRECTORY ../out/analysis
python -m app.evaluation.finalprep.charts ../out/analysis/metrics.json ../out/analysis/charts --study development
```

[Metrics](accelerated/metrics.json) · [Execution lock](accelerated/development_lock.json) · [Receipt](accelerated/development_receipt.json) · [Demo receipt](accelerated/demo_receipt.json) · [Charts in SVG and PNG](accelerated/charts/)

## Phase 16D readiness

**Prepared for a controlled evaluation handoff. No final evaluation has run.** The [protocol](PHASE_16D_EVALUATION_PROTOCOL.md) and [adapters](../backend/app/evaluation/finalprep/adapters.py) cover pinned in-memory scenario and command shards, input limits, deduplication and exclusions, public contract projection, pairing, call limits, disabled providers and completion checks. The chart generator accepts aggregate counts only. All five chart pairs were checked as SVG and 3360 × 1856 PNG.

The final source format, rights, counts and simulator compatibility remain unknown by design. Before execution, the authorized custodian must supply independent pins, reviewed contract projections, prior-data exclusions and a separate outcome oracle. Prove simulator fidelity on unrelated fixtures and freeze the chosen arm and configuration first. Keep B0 as the operational baseline. B5 remains experimental. No general production readiness claim follows from these development results.
