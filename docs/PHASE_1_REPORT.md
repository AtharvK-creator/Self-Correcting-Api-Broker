# SCAP 2.0 Phase 1 engineering report

## Outcome

The local database moved from `0002_scap_v2_intelligence` to `0003_pattern_integrity`. Existing 0001 and 0002 migration files were retained. The broker now stores the first failed execution, scoped pattern, graph relationships and failure event in one transaction before optional provider calls. A corrected execution has a separate request event. A failed correction adds another occurrence without triggering another retry. Manual and disabled modes cannot execute a correction automatically. Repeated broker correlation IDs receive HTTP 409 before upstream execution.

## Data preservation

An independent custom-format dump was saved outside the repository. Its SHA-256 is `C862DBEA22C05CD3C73ECC188A43EE294EE55A183DB53B6F8818495E6F2A867F`. An isolated restore matched the pre-upgrade inventory. Counts and ordered row checksums matched for populated historical tables before and after the migration. The local instance held 26 evaluations, 13 historical policies, one application and four environments. There were no live failure events, graph nodes, API registrations or recovery cases to convert. These paths were exercised on synthetic PostgreSQL history.

The migration adds three scoped defaults in production for the default application when the original built-in rules are present, active and unchanged. They cover retries, parameter renames and removing optional fields. The original 13 rules remain in the legacy environment. Other actions default to approval or hardcoded rejection. New registry entries use the seeded default scope. No historical record was assigned to production.

Historical patterns use a separate `legacy_v1_` namespace. Event timestamps and counts come from request-linked failures. Successful attempts can establish a case relationship when the evidence identifies one pattern. Existing context nodes alone do not establish an occurrence. History without an API stays unclassified. The validator reports such rows separately. The migration stops on contradictory ownership. Downgrade to 0002 refuses to truncate long fingerprints or discard approval justifications. Preserve a current backup and reconcile newer evidence before any rollback.

## Verification

- The pre-change run had 116 passes and two outdated graph vocabulary assertions.
- The final run passed all 137 tests in 106.17 seconds with one Starlette TestClient deprecation warning and no skips. The concurrency test took 1.53 seconds and the 10,000-event test took 85.74 seconds. The PostgreSQL suite covered 50 concurrent sessions producing one pattern, one corresponding node, 50 linked events and 50 occurrences. The 10,000-event test exercised sequential writes in a single transaction. These are correctness checks, not production throughput estimates.
- A disposable database exercised fresh upgrade, downgrade to 0001, populated upgrade, historical linkage and refusal of a lossy rollback. Injected graph failure rolled back all partial observation writes.
- A separate FastAPI smoke test registered an API, recovered from a simulated 429 and queried recovery details, memory, graph search and node inspection. It then validated committed rows. No real provider or upstream service was called.
- The local readiness endpoint returned HTTP 200 after migration. Use `python scripts/validate_v2_migration.py` inside the backend for read-only checks. Run `python -m pytest tests tests_integration` in the isolated Compose test environment. The migration test requires permission to create its own temporary database.

## Files changed in this phase

Paths below are relative to `backend/`.

| Area | Files |
|---|---|
| Database | `alembic/versions/0003_pattern_integrity.py`, `scripts/validate_v2_migration.py` |
| Models | `app/models/application.py`, `events.py`, `graph.py`, `recovery.py`, `registry.py`, `users.py` |
| Identity and ingestion | `app/failures/fingerprint.py`, `app/failures/patterns.py` |
| API | `app/api/v1/approvals.py`, `broker.py`, `graph.py`, `memory.py`, `registry.py` |
| Recovery | `app/broker/upstream.py`, `app/recovery/orchestrator.py`, `app/recovery/policy/engine.py`, `app/memory/service.py` |
| Graph and embeddings | `app/graph/service.py`, `app/embeddings/pipeline.py`, `app/embeddings/search.py` |
| Tests | `tests/test_feat002_models.py`, `tests/test_fingerprint.py`, `tests/test_graph_service.py`, `tests_integration/test_integration_pgvector.py`, `tests_integration/test_patterns.py`, `tests_integration/test_phase1_migration.py` |

## Boundaries

The v1 fingerprint uses scoped structural data, normalized paths and sanitized error keys. It ignores payload values. Path normalization is heuristic. Unusual opaque path segments and custom identifiers need review before onboarding new APIs. Never put credentials in paths. Only supported structural corrections are eligible for automatic execution. The LLM path starts new cases at PROPOSED. Similarity remains advisory.

Phase 2 still owns merge and split workflows. Phase 3 owns authenticated scope selection, RBAC and enforcement across every route. Existing middleware permits requests without an Authorization header on routes lacking an explicit dependency. Keep this development instance private. No frontend work, external publishing or production scale certification is included.
