# SCAP Phase 9 — approval execution, dispatch safety and production controls

## Starting point

Phase 8 already had authenticated environment scopes, PostgreSQL row security, policy and safety checks, a two-attempt limit, response verification and review decisions. Approving a proposal only changed a row. Duplicate protection depended on an observation being saved after network I/O. The new work builds on those controls without a database migration. The local Phase 8 checkpoint is `0cb8421`.

## Request and approval lifecycle

1. The client sends a UUID in `X-Correlation-ID` to `POST /api/v1/broker/execute`. Keep this UUID for reconciliation. SCAP generates one when absent. Supply upstream headers inside the JSON request, separate from the SCAP bearer token.
2. The broker commits a unique reservation to the scoped audit log before dispatch. An upstream `Idempotency-Key` or `X-Idempotency-Key` also reserves that key per API and environment across correlations. A key alone does not authorize automatic retry of a write. A matching active endpoint may explicitly declare idempotence.
3. If the best eligible correction requires review, the broker returns `approval_required` with an approval ID. A manual request also follows this path when a safe candidate exists. The broker stores a keyed digest over the request, destination and version. The original credential values stay with the caller.
4. An independent reviewer or administrator inspects `GET /api/v1/approvals/{id}` and posts a decision to `/approve` or `/reject` with an optional reviewer note. Reviewers see structural changes and a normalized path. Keep notes free of credentials. The decision records the actor and a digest of the reviewed proposal. Approval alone sends no upstream request.
5. The original caller posts the same broker JSON to `/api/v1/approvals/{id}/execute`. The console supports this flow, including entering an approval ID after reopening the page. Changing credentials or rotating the signing key invalidates the binding. Legacy decisions without reservations cannot dispatch.
6. The broker checks the lock, requester, reviewer, expiry, policy, candidate, active contract, applicable memory and remaining attempt count. It commits the selected candidate and consumed attempt before sending only the correction. The normal response verification and learning rules apply. The original request is never resent by the approval endpoint.

## Operations and limits

- A duplicate reservation returns HTTP 409. An interrupted dispatch can leave `DISPATCH_RESERVED` with no corresponding result. Inspect `GET /api/v1/audit/correlation/{uuid}`, execution history and the upstream provider's records before any new request. Treat the remote outcome as unknown. Reservations are intentionally retained with audit history. Reusing a new correlation and a new idempotency key creates a separate operation. Exactly-once remote side effects still depend on the upstream service.
- Approval expiry defaults to 1,800 seconds via `APPROVAL_TTL_SECONDS`. Expired entries are excluded from the pending queue. Audit history stays intact.
- `DISPATCHES_PER_MINUTE`, `RECOVERIES_PER_MINUTE` and `MODEL_CALLS_PER_MINUTE` default to 100, 50 and 10 per environment. PostgreSQL serializes reservations across workers. These count broker operations, including corrected dispatches, rather than individual network packets or SDK retries. The IP limiter remains process-local. Use a shared ingress limit for multi-replica traffic.
- Production needs a unique signing secret, provisioned PostgreSQL, exact HTTPS CORS origins and `UPSTREAM_ALLOWED_HOSTS`. Self-registration, API docs, live provider benchmark endpoints and automatic Compose migration on production startup are disabled. Apply migrations separately before deployment. The supplied Compose file remains a local development stack.
- Upstream connections use a validated public address with the original host and TLS name. Production requires verified HTTPS on port 443. Writes do not follow redirects. The broker asks for identity encoding and rejects compressed responses. The default request and upstream response limits are 1 MiB and 4 MiB. Imports retain their separate upload limit. Use `query_params` for query values.
- Set `LLM_ENABLED=false` to disable escalation. For production model use, configure provider credentials and a conservative `LLM_CALL_UPPER_BOUND_USD` within `LLM_COST_BUDGET_USD_PER_REQUEST`. Missing or excessive bounds suppress escalation. This is an operator estimate, not provider billing telemetry. Configure provider-side spending controls separately.

## Verification

All 248 backend tests passed in 120.28 seconds, including 21 new Phase 9 cases, the migration round trip and 10,000 observations. One Starlette TestClient deprecation warning remains. The original backend returned HTTP 200 on its readiness endpoint.

The [unit tests](../backend/tests/test_phase9.py) and [PostgreSQL integration tests](../backend/tests_integration/test_phase9.py) cover production settings, transport limits, review authorization, changed payloads and proposals, policy changes, expiry, rejection, concurrent execution, dispatch interruption and quota enforcement. Older wire tests now verify the pinned address and original host instead of bypassing resolution.

The production Next.js build passed. A headless Playwright check exercised sign-in, initial dispatch, review inspection, approval and corrected execution against mocked routes. Separate database tests used distinct accounts and enforced role separation. A production-mode application smoke check verified disabled documentation and registration, authentication and CORS with the database dependency stubbed. No customer service or paid model was called.

All migration and workload testing ran on disposable PostgreSQL and pgvector projects. Read-only validation of the existing database showed the same counts, including one application, four environments, 16 policies and 26 evaluation runs. No existing records were backfilled or removed.
