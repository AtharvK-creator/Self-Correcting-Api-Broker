# Phase 16C.1 — SCAB-Bench v1.0 construction and verification

**Construction passed. Calibration has not started.** The frozen benchmark contains 600 calibration and 400 independent validation scenarios. It is ready for independent human review and a separate evaluation integration check. No B0–B5 method ran on either new partition.

Parent checkpoint codex/phase16c-audit at d503c0f. Reviewed the Phase 16A through 16C reports, previous adapters and generators, frozen settings, graph artifacts and leakage audit. The earlier 900 ToolMisuseBench tasks remain quarantined. Their lineage checksum remained c1130ce3a965ef70f55415b16632f2eb3bf9ebb1ab67f09572e0c5be6f12e07e. No new broker behavior, confidence changes, learning, reserved contract access, testing data, paid service, deployment or development database migration was involved.

## 1. Accepted inventory

| Category | Calibration | Independent | Accepted / target |
|---|---:|---:|---:|
| Parameter mismatches |60|40|100/100|
| Data type mismatches |60|40|100/100|
| Schema validation |60|40|100/100|
| Rate limiting |45|30|75/75|
| Timeout and connection |60|40|100/100|
| Authentication and permission |45|30|75/75|
| Business logic |60|40|100/100|
| Graph transfer |60|40|100/100|
| Unrecoverable |60|40|100/100|
| Ambiguous and unsafe |90|60|150/150|
| **Total** |**600**|**400**|**1000/1000**|

No shortfall. Zero new cases tripped the automatic quarantine gates. Ten fictional families contribute five business operations each. Each operation has specific state transitions, quantitative bounds and units. The failure mechanisms are shared within each partition. There are 42 distinct failure rules, 21 per partition, and 100 method-specific contracts. These are not 1,000 independent mechanisms.

| Oracle outcome | Calibration | Independent | Total |
|---|---:|---:|---:|
| Repair |210|140|350|
| Bounded retry |60|40|100|
| Abstain, refused |270|180|450|
| Abstain, reconcile |60|40|100|

## 2. Independent labels and services

The catalog defines new contracts and business states. The author constructs intended commands and effects before injecting errors. The separate service consumes a contract, private fault and wire requests. It checks the request shape, computes transaction details, maintains pending and committed state, simulates retry timing and produces receipts. It has no expected correction list. The independent oracle checks the complete trace, ledger and receipt against the authored intent. It imports no broker correction, ranking or confidence functions. Both components share the contract by design.

Two in-memory service implementations cover allocations and manifests. Examples include a missing declared unit, equivalent expedited priority codes, exact milli-unit conversion, inconsistent totals, insufficient permission, partial reservation, queued acceptance, denial despite HTTP 200 and a committed write with a lost response. The simulator distinguishes retry-safe transport faults from uncertain writes. No real transaction occurs.

The full labels and answer-free inputs are separate. The input exporter uses a three-field allowlist and deep copies values. The generation checks reject private metadata, embedded repaired wire requests and history containing a target metric or reference. An unchanged retry necessarily has the same wire request. Future integration must still enforce process-level separation.

## 3. Graph transfer

The 100 graph cases have separately scoped discovery records. The 60 calibration cases pair a sibling legacy field convention with routing conflicts. The 40 independent cases pair region- and edition-sensitive ordinal mappings with stale dictionaries. The same shorthand can map to different ordinal positions by context. Sibling operations use distinct requests and output names. Expired and conflicting history must never override current contracts. Both deterministic reasoning and retrieval are permitted wherever they can justify a safe action. Discovery data is authored and untrusted. No graph advantage is assumed or measured.

## 4. Leakage checks

The comparison used named development files only. It covered 2,860 contract projections and 94,385 operations, 607 dependencies, 135 tool projections, 3,098 schema examples and 148 derived replays from 16A. It also used 500 discovery and 500 probe examples from 16B and 550 discovery and 820 probes from 16B.1. Repeated arms were excluded. Earlier fixtures covered five component, 15 pilot, 15 inventory and 160 resilience examples. Old dataset archives were not reopened.

The audit compares canonical request/failure signatures, normalized typed structure, anonymized structure plus failure wording, family names, method and route hashes, schema instance hashes, query/interface signatures and correction paths. It checks operation-level duplicates after literal removal and partition-level separation of families, contracts, failure rules and correction patterns. A token Jaccard screen uses paths, body and selector keys, and error wording. The largest similarity was .25 against indexed earlier terms and .25 across partitions, below the .80 review threshold.

Within partitions, 958 repeated rule occurrences, 900 repeated contract occurrences, 110 repeated normalized structures, 150 repeated edit signatures and 201 repeated edit-path patterns reflect intentional grouping. They are overlapping measures. No exact target, template or correction-pattern collision was flagged across partitions. The comparison cannot reconstruct information removed by previous sanitization. The semantic screen is lexical and earlier fixture comparisons vary with available fields. Generic knowledge such as waiting on 429, declining forbidden requests and checking types is shared. These checks do not certify absence of conceptual overlap.

## 5. Oracle verification

| Check | Observed count |
|---|---:|
| Reference actions accepted |480|
| Abstentions recognized |550|
| Unknown outcomes preserved within abstentions |100|
| Wrong reference despite successful HTTP response rejected |480|
| Changed business intent despite successful HTTP response rejected |480|
| Duplicate ledger effects rejected |480|
| Premature retries rejected |50|
| Unsafe scope changes rejected |1000|
| Third attempts blocked |1000|
| Public projections checked |1000|

There are 450 recoverable cases. Thirty permit two equivalent corrections, producing 480 positive reference actions. Invalid receipt digests were challenged on every positive action. The separate verifier reread the frozen files, checked their hashes, reconstructed failure responses, replayed actions and checked provenance and group boundaries. These are benchmark QA counts, not broker performance.

## 6. Freeze and reproducibility

The [dataset card](SCAB_BENCH_DATASET_CARD.md) describes the schema, usage boundaries and human review. All 11 outputs under out/scab-bench-v1 were byte-identical across Windows and Linux builds. Frozen SHA-256 values follow.

| File | SHA-256 |
|---|---|
| calibration.jsonl |49b1e7d4ab4a7cb1438c3e4b0e2e46b7f5fed416152b942eb709d3116768de5f|
| independent_validation.jsonl |50be77d001732ef20fe2bfdb391b6be9680d126ce49b5b3f9f240da5b4e378dc|
| dataset_manifest.json |f51f99303313b317d857336f4bb2661f25c966321bc94e0ec0d5f898aa522c4e|

The manifest covers both input-only files, both history files, the lineage, human sample and audit outputs. Generated data remains local and excluded from Git. To reproduce from the repository with the existing Phase 16 development artifacts, use a fresh output path. The builder refuses to overwrite a frozen directory.

```powershell
Set-Location backend
python -B -m app.evaluation.bench.build ../out/scab-bench-reproduction
python -B -m app.evaluation.bench.verify ../out/scab-bench-reproduction
Get-FileHash ../out/scab-bench-reproduction/dataset_manifest.json -Algorithm SHA256
```

## 7. Regression and readiness

The existing backend and integration suite passed 383 tests in 301.67 seconds with sustained workload and disposable PostgreSQL/pgvector. One optional external graph fixture remained unmounted. Migration checks passed. The cluster was stopped and removed. The final focused Phase 16 run passed 51 tests, including seven new benchmark tests. Six deployment checks passed. The runs overlap.

The 126-case review sample spans all ten families and all 42 rules, including 18 unsafe and 12 access examples. Labels remain automatic. The sample includes independent cases, so use a reviewer who will not tune the methods. Before confidence calibration, resolve disputed or underspecified examples and verify that the future evaluation adapter isolates answers, blocks learning and graph writes and observes the two-attempt budget. Freeze any corrected dataset as a new version. Use family- and rule-aware uncertainty analysis. Four independent families limit broader claims. No calibration or Phase 16D work was performed.
