# SCAP 2.0 Phase 3 — Application and environment isolation

## Roadmap verification

| Requirement | Starting point | Completed work |
| --- | --- | --- |
| TICKET-206 | Optional bearer check, operator-only pattern routes, some fixed default filters and several global ID lookups | Required authentication on data routes, shared FastAPI dependency, assigned scope validation, role checks and scoped reads and writes |
| TICKET-207 | Graph endpoint constraints and some service checks, no identical-vector isolation proof | Three-scope tests against PostgreSQL, pgvector, ASGI, recursive graph queries and a sample of the supplied call graphs |
| Blueprint §4 and handover | Composite graph constraints and scoped embedding joins | Restricted transaction role, 17 row-level policies, scope foreign keys, scoped API names and recovery correlation IDs, recorded reviewer identity |
| Dashboard compatibility | Anonymous fetch calls | In-memory sign-in, assigned environment picker, scoped fetches, view reset on switch and sign-out |

## Operator guide

Create an initial local account using the console. Replace the sample identity. The command prompts twice for the password. No operator credentials were created in the local project database.

```powershell
docker compose exec backend python -m scripts.create_pattern_admin --username operator --email operator@example.org --application default-application --environment production --role ADMIN
```

The account role applies across all its assignments. Use separate accounts if different roles are needed. Public registration grants no environment. Confirm identity before granting a registered account access. Obtain its UUID from the registration response or authenticated GET /api/v1/auth/me. Additional grants are audited and can be revoked independently of the default.

```powershell
docker compose exec backend python -m scripts.manage_scope grant --user-id <uuid> --application default-application --environment staging
docker compose exec backend python -m scripts.manage_scope revoke --user-id <uuid> --application default-application --environment staging
```

- ADMIN can manage scoped policies, lifecycle operations and approvals.
- DEVELOPER can manage APIs, execute requests, submit approvals and run evaluations.
- REVIEWER can approve and reject. VIEWER and READ_ONLY have read access only. Pattern lifecycle data and its operator audit require ADMIN.
- Use POST /api/v1/auth/token with form fields username and password. Send the bearer token on data routes. GET /api/v1/auth/scopes lists only assigned pairs.
- Omit both headers to use the default, or supply X-Application-ID and X-Environment-ID together. Scope assignments and active status are rechecked on each request. Revocation takes effect on the next request.
- Invalid credentials return 401. Missing assignments and forbidden actions return 403. An inaccessible resource or unassigned pair returns 404. Lists and analytics exclude other scopes.
- The dashboard keeps credentials for the session in memory only. Reloading requires another sign-in. Use HTTPS outside localhost.

## Database and deployment

Migration 0005_scope_isolation targets PostgreSQL 16. Its migration login must be able to create roles. A non-login runtime role is named with the prefix scap_runtime_ and the database name's MD5 suffix. The application login needs permission to SET ROLE to that role. The migration grants this to its current user. The role and scope settings are transaction-local and reapplied after the broker's observation commit. The database owner, maintenance scripts and privileged SQL sessions are trusted. Protect their credentials separately.

Cluster roles do not travel in a single-database pg_dump. For future restores, provision role membership and grants for the destination database name and verify row security before serving traffic. The migration refuses to adopt an existing role of the same name. Downgrades refuse to discard assignments or environment ownership. Scoped duplicates can also prevent restoring global uniqueness.

The pre-upgrade backup is outside the repository at ~/SCAP-backups/scap_phase3_pre0005.dump. SHA256 is 4BC6E8353DEFD29569FE21E2745DE567349D3D15402644A3B2C4C01DA050CE3E. Upgrade, downgrade and re-upgrade succeeded on a restored copy. The combined checksum over all original data columns, excluding Alembic metadata, matched before and after local upgrade and on the restored copy. All 26 historical evaluation rows have unknown environment ownership and remain available to maintenance SQL only. Assign them only after verifying provenance.

## Verification

- 153 tests passed in the full isolated run, including 10,000 observations and concurrent writers. After strengthening recovery and cache checks, 152 passed again with the long observation test deselected. One Starlette test-client deprecation warning.
- The archive test uses the first 80 directed edge observations from supervised_call_graphs.json. Mount archive.zip read-only at /fixtures/archive.zip to enable it. The synthetic equivalent always runs. Identical external identifiers and identical 128-dimensional vectors were used across two applications and two environments of the first application.
- The spreadsheets and Rootly logs lack authoritative ownership labels. No external dataset was imported into application storage. Upstream responses and model calls were simulated.
- Frontend TypeScript checking passed. Playwright verified sign-in, dashboard navigation, a change from 194 test requests to zero after switching environments, and sign-out. The development server reported a missing favicon.
- Local readiness passed, anonymous registry access returned 401 and scripts/validate_v2_migration.py passed. This verifies the Phase 3 acceptance criteria. Production infrastructure hardening and Phase 4 graph traversal work remain separate.
