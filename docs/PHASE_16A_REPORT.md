# Phase 16A — Development dataset verification

**Decision. Ready for local Phase 16B data review with restrictions.** Stop at this checkpoint. No training, calibration, live API calls, DB ingestion, recovery promotion or deployment. The [Phase 15 baseline](PHASE_15_REPORT.md) is `fd8a99f`. The broker, policies, idempotency reservations, two-attempt limit, positive learning gate and migrations are unchanged.

## Source accounting

The four named development files were opened read-only. Their SHA-256 digests matched after processing and again at verification. The local manifest (local only) records input hashes, all family counts and the batch size. Generated files stay under ignored `out/phase16a-verified/` and are excluded from Git. This is local data handling, without redistribution clearance.

| Source and counting unit | Inspected | Compatible before deduplication | Rejected | Collapsed | Accepted unique | Development |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ToolMisuseBench training task | 6,000 | 4,995 | 1,005 | 4,860 | 135 | 135 |
| IDEA API dependency row | 633 | 633 | 0 | 26 | 607 | 607 |
| JSON Schema conformance example | 3,177 | 3,119 | 58 | 21 | 3,098 | 3,098 |
| APIs.guru contract document | 4,138 | 4,069 | 69 | 0 | 4,069 | 2,860 |
| **Total** | **13,948** | **12,816** | **1,132** | **4,907** | **7,909** | **6,700** |

Inspected equals rejected plus collapsed plus accepted unique. An oversized member counts as inspected at the archive metadata gate. Accepted records include 593 reserved and 616 quarantined contracts. Only development records enter features, mock derivation and graph exports.

| Duplicate measure on compatible rows | Tools | IDEA | Schema | Directory |
| --- | ---: | ---: | ---: | ---: |
| Repeated source-content fingerprints | 0 | 2 | 7 | 0 |
| Additional identical sanitized projections | 4,860 | 26 | 21 | 0 |
| Additional records sharing a structural signature after projection deduplication | 90 | 11 | 1,962 | 954 |

Source fingerprints use parsed training objects, workbook cell dictionaries, schema plus compatibility and test object, or original YAML bytes. Identical projections collapse by source, family, version and sanitized payload. Source-content repeats are included in the projection accounting, never added again. Near matches flag candidates and do not imply equivalent semantics. `lineage.jsonl` retains all 12,816 compatible source positions and content digests, including collapsed rows. `rejected.jsonl` records rejection reasons and locators. Archive locators use the SHA-256 of the canonical JSON member name, with group and case indexes where applicable.

## Quality, compatibility and licensing

- **ToolMisuseBench**. All 6,000 rows declare train, with 6,000 distinct task IDs and seeds. There are 1,005 tasks with no injected fault, 3,996 single-fault plans and 999 two-fault plans. No-fault rows are excluded from the failure adapter. The remaining tasks comprise 1,260 each for CRUD, retrieval and files, plus 1,215 scheduling tasks. The projection retains tool and argument structure, fault type, call index, severity and declared recoverability. Variations in seed, instruction, initial state, free text and literal payload values do not distinguish projections. The 4,860 collapses do not mean those source tasks were identical. No license grant was identified in the supplied standalone training file.
- **IDEA**. The 40 API-specific sheets follow 27 overview and analysis sheets. Six API sheets have headers only. All 633 source dependencies have operation, parameter list, description, symbolic relation, type and arity. The adapter reads stored XML values without evaluating formulas, copying descriptions or visiting links. Six accepted parameter-list counts differ from the stated arity under simple comma parsing. Preserve the relation and require review before using those parameter bindings as executable constraints. No explicit reuse grant was identified in the supplied workbook.
- **JSON Schema**. The explicitly supplied development archive uses internal paths named `validation/tests` and `annotations/tests`. These are conformance fixtures from that archive. No separate validation or testing split was opened. Retain the 3,119 Boolean validity cases and reject the 58 annotation-only cases without such labels. There are 1,586 valid and 1,512 invalid unique examples. Some 126 unique cases declare external resources that were never resolved. The archive LICENSE contains the MIT permission notice. Preserve it with any permitted redistribution.
- **APIs.guru**. Accepted Swagger 2.0 and OpenAPI 3.0/3.1 operations are structural projections. Twenty YAML members exceed 4 MiB, 14 have no usable paths and 35 fail adapter parsing or structural checks. These are adapter exclusions, not proof the original specifications are invalid. No remote references were resolved. The directory LICENSE contains CC0 1.0. Its README distinguishes author contributions from publicly collected definitions. Of accepted documents, 2,883 lack an explicit info.license declaration, including 1,833 development documents. A declaration alone does not establish downstream rights. Keep source attribution and review per-definition terms before sharing.

**Missing ground truth.** None of the 7,909 accepted unique records has an independently verified successful broker correction. Contracts describe interfaces, dependencies describe constraints, schema labels describe instance validity and tool plans describe synthetic faults. Imported corrections and mock responses cannot count as trusted outcomes. All source projections are marked untrusted with verified recovery false. There are zero positive recovery examples and zero RESOLVED_BY edges.

## Distribution and leakage checks

| Development category | Count |
| --- | ---: |
| Contract knowledge | 2,860 documents and 94,385 operations |
| Parameter dependencies | 607 |
| Schema examples | 3,098 |
| Failure plans | 135 |
| Verified recovery evidence | 0 |
| Derived mock scenarios, counted separately | 148 |

The 721 development family labels include 682 directory providers, 34 IDEA sheet IDs, four tool domains and one schema collection. These namespaces are not a count of distinct real companies. Largest provider counts are azure.com 924, googleapis.com 362, amazonaws.com 361, apisetu.gov.in 181 and twilio.com 45. The directory includes 1,227 Swagger 2.0, 1,624 OpenAPI 3.0 and nine 3.1 development documents. IDEA projections include 199 Requires, 113 ZeroOrOne, 108 OnlyOne, 107 arithmetic or relational, 38 AllOrNone, 21 Or and 21 Complex. The 135 task projections contain 54 timeout events and 27 each for rate limiting, schema drift, authorization denial and adversarial feedback.

- **Unseen provider reserve** covers 150 documents across adyen.com (56), sportsdata.io (35), amadeus.com (31), apideck.com (16), codat.io (6) and deutschebahn.com (6). These were selected within the supplied development inventory, before model training.
- **Version reserve** covers 443 documents. Select one deterministic version digest per multi-version directory service outside reserved providers. This is not a chronological split. After overlap removal, 314 reserved versions have a development sibling for the same service. The other 129 are unsuitable for a pure within-service comparison.
- **Structural signatures** use sorted method and normalized route identities for contracts, family and tool/fault sequence for tasks, family plus operation and sorted fields for dependencies, and schema identity plus instance type for conformance cases. Quarantine 616 development candidates whose structural signature occurs in either reserve. Only manifest references are written for held-back and quarantined documents.
- **Measured overlaps with development** were zero reserved provider IDs, zero reserved service-version pairs, zero identical record IDs and zero matching reserved structural signatures. The checks do not detect every vendor alias, paraphrase or partial route overlap. Use independent labels before generalization claims.

## Local replay and graph preparation

The [in-process mock](../backend/app/evaluation/development/mock.py) accepts only development scenarios on two fixed routes. It never opens a network connection, accepts a correction or touches memory. It evaluates representative typed values or maps a first-call fault to a controlled reply. These mappings are synthetic. The [Phase 15 interface](../backend/app/evaluation/scenarios.py) still checks each batch, 500 rows maximum, with a default compiler batch of 250, 65,536-character serialized row checks and duplicate ID protection across batches.

All 148 derived cases replayed and matched their fixture expectations. These include 67 primitive schema examples (17 HTTP 200 and 50 HTTP 422), 27 timeouts, 27 HTTP 403 and 27 HTTP 429. The first build caught a draft-specific integer mismatch. An older fixture rejects the floating literal 1.0 as an integer. Numeric representation and compatibility are now retained and tested. No source label was modified. Mock agreement is not recovery performance.

The independent [output verifier](../backend/app/evaluation/development/verify.py) checked parent coverage, identities, untrusted flags, replay results and referential integrity. All 6,700 development records have contextual feature rows. The graph contains 105,819 nodes and 109,129 edges, including 94,385 operation declarations. It contains no trained vectors. Full counts by type are in the manifest.

Raw instructions, credentials, initial states, prose, URLs, response bodies and examples are omitted from the exports. Parameter names are screened, and path, version and instance identities are hashed. A local pattern scan flagged three operation rows containing long dotted parameter identifiers. Review identified no credentials in those matches. Hashes are linkable pseudonyms. The projection and scan do not guarantee anonymization. The indexes and deduplication keys grow with the unique record count. The compiler stages operations on disk and processes source files and bounded archive members incrementally.

## Regression and preservation

- Windows SQLite regression passed 239 checks, including seven Phase 16A tests. One PostgreSQL-only check skipped there. Six deployment unit tests passed.
- Docker Desktop was stopped. Automatic approval review rejected a proposed guarded Docker start due to service interruption and migration risk. That command did not run. The existing development database was neither connected to nor migrated. Its current row counts were not independently rechecked.
- Used separate disposable Ubuntu PostgreSQL 16 clusters with pgvector, loopback-only listeners and random credentials. The first run with sustained testing passed 338, skipped one optional external archive and failed one synthetic vector regression due to missing pkg_resources. The two-minute workload passed. Installed the local setuptools compatibility wheel into the temporary environment. The fresh run passed **345 tests** including the vector regression and seven ingestion checks, with two skips in 189.02 seconds. The opt-in sustained test had already passed and the optional external graph archive remained deliberately unmounted. Database integrity validation passed. The suites overlap.
- Both temporary clusters were stopped and the private Ubuntu work directory removed. The Windows source files and previous Git checkpoint remain intact. Free pinned dependency packages were installed for the test environment. No paid provider or external target API was invoked. The existing synthetic graph unit regressions did not use the four development sources.
- No unresolved failure in the executed checks. The optional external archive regression is unverified here. No independent accuracy, retrieval, latency, or model-quality claim is made.

## Reproduction and handoff

From backend with Python 3.11 or newer, PyYAML and Pydantic 2 installed, choose a fresh destination. The compiler refuses an existing output directory. The four exact input names are listed in [sources.py](../backend/app/evaluation/development/sources.py). Only consume a run with a completed manifest and successful verification.

```powershell
python -B -m app.evaluation.development.pipeline "$HOME/Downloads" ../out/phase16a-new
python -B -m app.evaluation.development.verify ../out/phase16a-new
python -B -m pytest -p no:cacheprovider tests/test_phase16a.py
```

Use development.jsonl, operations.jsonl and features.jsonl for reviewed structural work. Keep derived.jsonl separate. Treat nodes.jsonl and edges.jsonl as candidate graph artifacts only. Keep reserved.jsonl, lineage.jsonl and rejected.jsonl out of model inputs. Recheck family aliases, unresolved references, dependency arities and license provenance before expanding scope. Phase 16B has not started.
