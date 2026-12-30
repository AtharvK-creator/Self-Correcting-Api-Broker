# SCAP 2.0 Phase 2 | Deduplication and graph integrity

## Scope and result

The roadmap in section 11 of the architecture blueprint identifies tickets 204 and 205. The starting point was revision `0003_pattern_integrity`. Phase 1 had already introduced scoped unique keys, a trigger that copied the source node's scope onto edges, composite foreign keys, and scoped vector searches. The original trigger raised a generic database exception for inconsistent endpoints and could rewrite a supplied edge scope. Neither graph writer checked both endpoints before writing. There was no operator workflow for merging or splitting patterns.

### Ticket 204

Both repository paths now verify the supplied application, environment and endpoint IDs. Database revision `0004_graph_lifecycle` checks scope before the existing trigger derives ownership. Inconsistent endpoints and explicit mismatches raise SQLSTATE 23503 on insert and update. The migration retains existing constraints, adds unique lineage indexes, checks operator evidence, protects committed lineage edges against edits or removal, and validates the final merged status at commit.

### Ticket 205

Operators can review patterns, merge matching defects and configure prospective splits. A merge requires two active patterns in the same application, environment, API, endpoint, method, failure class and status code. It marks the source MERGED, records MERGED_INTO, and transfers the count and time range into the destination. Old events and recovery cases keep their original foreign keys. Future observations follow the merge chain. For totals, sum active patterns only. The source retains a frozen historical count. Similarity never initiates a merge.

The roadmap leaves the split predicate open. This implementation supports one non-sensitive X- header presence rule per active v1 pattern. No header value is examined or stored by that rule. The first matching future failure creates the v2 pattern and its SPLIT_FROM edge. Other observations retain the original fingerprint. No empty child or historical reassignment is produced. Replacing active rules and merging a pattern with an active rule are intentionally blocked. Scoped transaction locks coordinate concurrent ingestion and decisions. A failed write rolls back statistics, audit and edge changes together.

## Administration

These routes require a signed-in active administrator with both scope IDs assigned. The server reads the scope from the user's database record. Public registration cannot create administrators or reviewers. No live credentials were created during this phase. For the first operator, a trusted local administrator can run the following from the project root and supply the new password interactively.

```powershell
docker compose exec backend python -m scripts.create_pattern_admin --username operator --email operator@example.org --application default-application --environment production
```

Replace the example username and email. The command refuses to replace an existing account. Sign in at `POST /api/v1/auth/token` with form fields username and password. Send the resulting bearer token only to the local backend.

| Method and route | Input or result |
|---|---|
| GET /api/v1/failure-patterns | Scoped pattern inventory, limit and offset |
| POST /api/v1/failure-patterns/{source_id}/merge | `{"target_id":"<UUID>"}` |
| POST /api/v1/failure-patterns/{source_id}/split | `{"header_present":"X-Schema-Version"}` |
| GET /api/v1/failure-patterns/audit | Scoped operator decisions with actor IDs and evidence |

The legacy public audit listing excludes operator records. Password verification uses bcrypt directly to avoid a passlib incompatibility in the installed image. New passwords must fit 72 UTF-8 bytes.

## Verification and rollback

A custom-format backup was restored in an isolated PostgreSQL 16 container. Its SHA-256 was `0F9E22034509C51B0A6B47A104F66A1835CFBC9749722A4D6F5CFB504C7657BE`. Upgrade, downgrade to 0003 and re-upgrade succeeded on the restored copy before operator actions. Once lineage or split rules exist, the downgrade refuses to discard them. Use a verified backup and reconcile any intervening writes.

The live starting inventory included 26 evaluations, 16 policies, one application and four environments. There were no live users, graph nodes or failure records. Lifecycle behavior was exercised on isolated PostgreSQL fixtures. No external models or upstream APIs were needed.

The live upgrade reached `0004_graph_lifecycle`. All 23 table counts and ordered data checksums matched the upgraded backup. Only Alembic's revision changed. Readiness reported a healthy database. An unauthenticated request to the operator API returned HTTP 401.

The full run passed 145 tests in 109.23 seconds. This included the 50-session test (1.53 seconds) and the sequential 10,000-event test (90.06 seconds). A follow-up run added the provisioning test and passed 145 tests in 23.30 seconds with only the 10,000-event test deselected. Across both runs all 146 distinct tests passed. There was one Starlette TestClient deprecation warning. All nine Phase 2 tests passed together. Tests covered repository and SQL integrity checks, competing merges with concurrent writes, split races, preserved historical associations, rollback, active-role checks and scoped operator auditing. A separate downgrade attempt after lineage creation failed as intended. These timings describe test workloads only.

## Files

- Database and validation — `backend/alembic/versions/0004_graph_lifecycle.py`, `backend/scripts/validate_v2_migration.py`.
- Graph and ingestion — `backend/app/graph/service.py`, `backend/app/models/graph.py`, `backend/app/failures/patterns.py`, `backend/app/failures/lifecycle.py`, `backend/app/recovery/orchestrator.py`.
- Operator API — `backend/app/api/v1/patterns.py`, `backend/app/api/v1/audit.py`, `backend/app/main.py`.
- Authentication — `backend/app/api/v1/auth.py`, `backend/app/auth/jwt.py`, `backend/requirements.txt`, `backend/scripts/create_pattern_admin.py`.
- Tests — `backend/tests/test_feat002_models.py`, `backend/tests_integration/test_phase2.py`.

Full route-wide authorization, row-level security evaluation and multi-environment access management remain Phase 3 work. Keep the deployment private. No automatic case promotion between environments was added.
