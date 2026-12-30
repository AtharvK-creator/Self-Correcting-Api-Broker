# SCAP 2.0 Phase 5 verification

[Roadmap](SCAP_2.0_FINAL_ARCHITECTURE_BLUEPRINT.md) · Phase 5, Import and Integration

The existing registry, import history model, scope controls and graph provided the storage foundation. Phase 5 connects uploaded specifications to these components.

| Ticket | Delivered | Verification |
| --- | --- | --- |
| 210 | Offline OpenAPI 3.x JSON/YAML and Postman Collection 2.1 JSON parsing, secret filtering and cycle detection | A recursive schema returns HTTP 422 with the offending reference path. Tests check that embedded credentials stay out of responses and stored data. |
| 211 | Scoped previews, registration, import history and audit events | PostgreSQL integration tests cover permissions, tenant boundaries, concurrent registration, persistence and graph links. |

## Try an import

1. Sign in as an ADMIN or DEVELOPER for the intended application and environment. For first-time account setup see [Phase 3](PHASE_3_REPORT.md). The local database had no users at verification time.
2. Open the API registry at `/apis`. Select the format and upload [orders.openapi.yaml](examples/orders.openapi.yaml) or [inventory.postman_collection.json](examples/inventory.postman_collection.json).
3. Select **Preview import** and check the base URL, paths, methods, warnings and counts. A preview creates no rows.
4. Choose **Register endpoints** to persist the catalog and graph links. Existing API names in the same scope are protected. A conflict disables registration in the preview and returns 409 on a direct registration attempt. Review recent imports in the panel.

## HTTP contract

All routes use the existing authenticated application and environment scope.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/v1/integrations/import/openapi` | Preview or register an OpenAPI document |
| POST | `/api/v1/integrations/import/postman` | Preview or register a Postman collection |
| GET | `/api/v1/integrations/imports` | Scoped history with limit and offset |
| GET | `/api/v1/integrations/imports/{import_id}` | Sanitized import details |

Send multipart form data with `file` and optional `base_url`. Optional `application_id` and `environment_id` must match the authorized scope. **POST registers by default.** Set `dry_run=true` in the query or form for a preview.

Registration writes the scoped catalog, versions, parameters, graph relationships and import record in one transaction. History records a generated source label, checksum and sanitized results. The audit event identifies the actor. Parsing failures and name conflicts on registration create failed import records. Previews, access denials and uploads rejected before parsing create no import history.

## Boundaries

- Files are limited to 5 MiB, with a 64 KiB multipart allowance. Parsing limits include depth 20, 50,000 items, 2,000 operations and 50 base URLs. Oversized uploads return 413.
- Only local references are supported. YAML aliases, anchors and explicit tags are blocked. Parsing never fetches references, executes collection scripts or sends requests to imported endpoints.
- The importer extracts registry metadata and schema shapes. It does not validate every feature of either standard. OpenAPI defaults to the first server. Supply a base URL override for unresolved server configuration. Postman script-defined variables are unavailable.
- Raw files, original filenames, example payload values and header values are excluded from storage. Detected secrets use the marker `[REDACTED_IMPORT_SECRET]`. Review previews for sensitive text before registering.
- The parser keeps the first duplicate operation with a warning. Re-importing an existing API under the same name cannot update it.

## Verification and preservation

- 47 focused tests passed, including 43 parser tests and four PostgreSQL integration tests. The full backend suite passed 206 tests in 118.47 seconds with one Starlette TestClient deprecation warning.
- Frontend TypeScript checking passed. Playwright previewed and registered both fixtures in a disposable environment, verified two registry entries and two completed history records, then confirmed that a duplicate preview blocked registration.
- Tested fresh migrations and rehearsed upgrade, downgrade and re-upgrade on a restored copy. Applied `0006_catalog_imports` to the local database from `0005_scope_isolation`. The migration adds a nullable endpoint matching path and scoped access controls. Downgrade is guarded when imported mappings exist.
- Pre-upgrade backup file on the development machine was `scap_phase5_pre0006.dump`. SHA-256 was `70FAF4B61755871BF787C72AB5B65D5FB5739C15F79A5FF8EE2B1E165D4481E8`.
- The combined checksum of original application rows matched before migration, after restore and after the local upgrade, excluding the migration revision. SHA-256 was `8d03aa968a0e0d91f863c44357f3dd6ceb8f4c05c050d52f9374cd05c70bfd17`.
- The migration validator passed with 19 row security policies. The running backend reported ready, exposed all four routes and returned 401 for unauthenticated history access. No fixture imports or accounts were added to the local database.
