# Phase 16D evaluation protocol

**Prepared only. Final testing remains sealed.** No dataset was inspected to infer this interface. Source-specific compatibility, licenses, eligibility and counts are unknown. The code accepts in-memory normalized bytes. It cannot discover datasets or launch an evaluation.

## Authorization and freeze

1. Obtain separate authorization naming the final source, permitted split, evaluation scope and permitted local transformations. Record the custodian, source version, license, provenance, upstream digest, permitted family list and any unresolved rights. Do not use a public test split as development material.
2. Before accessing any final row, lock the protocol, repository commit, runtime environment, dependency versions, policy and deadline settings, confidence table, graph assets, memory snapshot, model configuration, public contract catalog and evaluator code. Record SHA-256 for each. Verify all pins at startup and shutdown. Do not fit parameters, add mappings, train on final cases or modify external services.
3. Require independent label custody. Freeze approved reference actions, exclusions and mock behavior separately from the catalog. Record ground-truth origin. Mark machine labels provisional unless independent reviewers actually sign off. No gold answers, corrected examples, review fields, test-specific aliases or hidden business state may be copied into public contracts. Schema review must check free text too. Automated key filtering cannot detect arbitrary semantic leakage.
4. Use only disposable, marked PostgreSQL with a unique loopback port and local simulator. Disable all providers, positive learning and cross-job caches. Verify table write barriers, graph snapshots, mock responses, simulator state, receipts, late replies, interrupted requests and unknown commits using unrelated fixtures first. Never connect to the development database.

## Input and execution boundary

The trusted evaluator uses `app.evaluation.finalprep.adapters.prepare(data, catalog, pins, excluded=...)`. Neither file paths nor remote locators are accepted. Supply immutable UTF-8 bytes, plus `Pins(format, count, dataset_sha256, catalog_sha256)` from the previously approved manifest. Never obtain a trusted pin by hashing the same untrusted input at run time.

- Shards contain 1–500 JSONL records up to 65,536 bytes each and 32 MiB overall. The companion catalog is a JSON object of at most 5 MiB mapping contract keys to single-operation OpenAPI documents. Only local relative routes and reviewed synthetic payloads are eligible. Credential-like material, external references, examples, duplicate keys, endpoint mismatches, non-finite numbers and unknown fields are rejected.
- The `scap.scenario.v1` adapter applies the existing validator to holdout cases with no pending review. It releases only method, relative path, query, body, empty headers and the pinned public contract. Its scripted replies are insufficient to prove recovery. Require a separate stateful simulator and independent receipt oracle for verified claims.
- The `scap.command.v1` adapter accepts exactly schema_version, split (`holdout`), id, contract and original_request. The request includes method, path, query, body and headers. Header names are restricted to If-Match, X-Site and Content-Type with short printable values. The trusted evaluator privately joins outcomes by ID. This is a normalized interface, not a claim that an unseen dataset conforms.
- Supply `excluded` as a frozenset of banned SHA-256 values over canonical JSON arrays of public document and original wire. Include all previous development, calibration, validation and memory evidence where comparable, plus earlier shards. Check IDs globally across shards. Independently audit shape, edit, template, family, version and semantic overlap before execution. Declare overlap and under-specified cases. Quarantine ambiguity without changing labels or reporting unknown outcomes as wins. Report exclusions and reasons before comparing methods.
- Validate every shard before releasing jobs. `Plan.jobs()` yields index, arm, independent contract copy, original wire and disabled mock flag. Keep identifiers in the evaluator. Use disjoint index spaces per shard. The broker must receive the first response only after its original dispatch. Only a separately authorized evaluator may connect this iterator to the isolated worker and a source-compatible simulator. Never replay against actual upstream APIs.
- Rotate B0–B5 for equal initial conditions per scenario. Use fresh scopes, unchanged verified evidence and at most two upstream calls. Refuse external sockets. Use an exclusive run marker, flush each result, preserve partial logs and stop on integrity faults. No selective retries or tuning after exposure. `verify_completion(plan, traces)` checks uniqueness, pairing, unchanged first wire, protected route and headers, disabled model calls and attempt budget. Require independent checks of ledger, actual receipts, timing, graph and memory immutability too.

## Estimands and stop rules

Primary contrast is paired B5 versus deterministic B0. B1–B4 serve as secondary paired controls. Report per source, family, template and action class. Pool only compatible tasks with common label semantics. Use all predeclared eligible pairs. Record missing jobs separately. Suppress comparative conclusions after incomplete runs.

|Measure|Numerator|Denominator|
|---|---|---|
|Recovery|Allowed second requests with independently verified service state and in-window receipt|Recoverable cases|
|Command repair|Verified edits|Repair labels|
|Retry success|Verified unchanged replays|Retry labels|
|Precision|Verified recoveries|Second dispatches|
|Correct abstention|One call with expected state and no false claim|Abstention labels|
|Candidate coverage|Safety-passed finalists before history veto|All cases and recoverable cases separately|
|Incorrect transfer|Incorrect dispatches using transferred evidence|Dispatched transfers|
|False claims|Claims failing any verification condition|Claimed successes|

Keep unknown commits and pending outcomes separate from confirmed failures. Never repeat an uncertain write to resolve timing. Record unsafe corrections, duplicate effects, graph-exclusive and deterministic-exclusive paired wins, retrieval coverage and eligible history. Distinguish empty history from failed retrieval. Report unavailable metrics for empty denominators. Use a monotonic clock including waits, nearest-rank P50/P95/P99, CPU time, wall time, peak memory and concurrency. Publish paired counts and 95% sensitivity intervals from resampling whole families and templates separately. Limit probability diagnostics to pre-specified supported bins and do not refit.

## Aggregate charts

Use the offline generator only with approved summary counts. From backend, the following example targets development results.

```sh
python -B -m app.evaluation.finalprep.charts ../docs/accelerated/metrics.json ../docs/accelerated/charts --study development
```

Input maps B0 through B5 to recovery, repair, retry, precision and abstain counts. Each metric uses integer k and n. The generator checks denominator pairing except where dispatches differ. It renders SVG and 320-dpi PNG figures with descriptive Wilson intervals. Use a new output folder for each run. Final evaluation requires a separate frozen authorization and verified data adapter. Stop after preparation.
