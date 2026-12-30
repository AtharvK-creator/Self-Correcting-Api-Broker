# SCAP 2.0 Phase 7 operational audit

[Roadmap](SCAP_2.0_FINAL_ARCHITECTURE_BLUEPRINT.md) · Sections 9 and 11 · 23 December 2026

**Result — Both tickets passed within the tested scope.** All 209 existing backend tests and the new sample lifecycle test passed. No functional regression was observed. The high fan-out request stayed below its 10 ms P95 target. Dense, concurrent and vector workloads have different performance limits.

## Scope and previous work

Phase 4 already supplied bounded traversal, row-level security (RLS), a query-plan measurement harness, fan-out, dense mesh, convergence, graph archive and 10,000-node tests. Phase 5 supplied scoped imports. Phase 6 supplied the explorer and trace UI with mock upstream tests. The remaining gaps were exact 1,000- and 100,000-node measurements, a mixed workload at 100,000 nodes, vector retrieval and storage measurements, and an imported service whose own validation and state prove the correction worked.

## TICKET-214 — Scale and performance

The [scale benchmark](../backend/scripts/benchmark_phase7.py) uses the existing [Phase 4 measurement functions](../backend/scripts/benchmark_phase4.py). The run used Docker, PostgreSQL 16.15 and pgvector 0.8.6. Distinct application and environment scopes shared one database. The benchmark asserted fixture counts, active RLS, materialized frontier sizes, HTTP success, stable level counts, absence of temporary writes in sampled plans and committed evidence updates.

Measurements below are milliseconds. ASGI includes authentication, scoped database access, traversal and response serialization with an in-process HTTP client. Five warmups preceded 60 sequential requests per topology. SQL uses ten EXPLAIN ANALYZE samples. SQL plus fetch includes database execution, driver transfer and decoding. The NetworkX adapter is timed separately. Phase timings are independent and should not be added.

| Fixture | Stored nodes | Stored edges | SQL P95 | SQL + fetch P95 | NetworkX P95 | Service P95 | ASGI P50 | ASGI P95 | Requests/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Small | 1,000 | 5,000 | 0.611 | 1.450 | 0.159 | 2.736 | 4.898 | 7.352 | 189.5 |
| Large with 100,000 failure events | 10,000 | 50,000 | 1.423 | 1.744 | 0.204 | 2.977 | 5.412 | 7.713 | 173.6 |
| Scale | 100,000 | 500,000 | 1.944 | 1.449 | 0.106 | 2.295 | 5.132 | 7.202 | 185.1 |
| High fan-out | 1,001 | 1,000 | 0.927 | 1.955 | 0.058 | 2.359 | 4.603 | 5.527 | 210.0 |
| Cyclic mesh | 100 | 2,500 | 2.111 | 3.356 | 0.463 | 5.219 | 8.826 | 11.650 | 109.9 |
| Ten converging paths | 32 | 40 | 0.867 | 1.481 | 0.096 | 2.439 | 4.798 | 7.549 | 196.3 |

### Retrieval boundaries

The public request used depth three, a 25-node frontier, 100-node maximum and 500-edge maximum. The convergence service check used a fourth internal level to verify that ten paths converge to a single node. The mesh reached the edge limit. The 100,000-node run returned 56 nodes and 55 edges. The result measures bounded exploration, not a full graph download or 100,000-node browser render.

| Fixture | Materialized levels | Returned edges in service | Estimated edge rows scanned | Shared buffer hits |
|---|---|---:|---:|---:|
| Small | 1 / 5 / 25 / 25 | 55 | 436 | 501 |
| Large | 1 / 22 / 25 / 25 | 89 | 623 | 960 |
| Scale | 1 / 5 / 25 / 25 | 55 | 436 | 649 |
| High fan-out | 1 / 25 | 25 | 2,000 | 292 |
| Mesh | 1 / 25 / 25 / 25 | 500 | 3,201 | 512 |
| Converging paths | 1 / 10 / 10 / 10 / 1 | 40 | 1,320 | 210 |

The fan-out response reported 975 omitted children. Only 25 children entered the frontier, within the 75 non-root budget. Exact overflow counting still examines additional rows. The sampled warm plans had zero shared block reads and zero temporary block writes. The Python process RSS delta was 0 KiB across each timed service loop. This measures retained memory change after warmup and excludes peak usage during seeding. Wire-only latency was not isolated.

**Loopback HTTP** including TCP measured 6.106 ms P50 and 8.522 ms P95 for fan-out. The [Phase 4 baseline](PHASE_4_REPORT.md) was 8.154 ms P95. Large-graph ASGI P95 rose from 7.074 to 7.713 ms while mesh P95 fell from 16.108 to 11.650 ms. The new database includes an additional 500,000-edge fixture. The single-run differences do not establish a trend.

### Concurrent readers and writers

| Fixture | Workload | P50 ms | P95 ms | Reads/s |
|---|---|---:|---:|---:|
| 10,000 nodes | Four readers, 20 three-hop requests, five commits | 18.011 | 76.695 | 133.1 |
| 100,000 nodes | Four readers, 40 one-hop requests with evidence, ten commits | 17.787 | 25.077 | 194.1 |

All 60 reads succeeded. The larger fixture ended with evidence count 11 on each of the five updated edges. These workloads use different depth and response sizes. The smaller database was not intrinsically slower. The 10 ms acceptance threshold applies specifically to high fan-out. Concurrent latency warrants monitoring before setting production targets.

### Embeddings and storage

The [vector benchmark](../backend/scripts/benchmark_phase7_vectors.py) progressively added seeded 128-dimensional synthetic vectors to the 100,000-node scope. The existing similarity service ran 65 self-queries at each size under RLS, with the first five excluded from timing. Each query returned the expected top match above 0.999 cosine similarity. The service used its default 0.70 similarity threshold and a ten-result limit.

| Vectors | P50 ms | P95 ms | Embedding relation and indexes, bytes | Total benchmark database, bytes |
|---:|---:|---:|---:|---:|
| 0 | — | — | 139,264 | 384,154,647 |
| 1,000 | 0.968 | 1.232 | 1,466,368 | 385,539,095 |
| 10,000 | 17.182 | 20.872 | 13,254,656 | 397,376,535 |
| 100,000 | 29.447 | 32.659 | 130,818,048 | 514,997,271 |

Across all fixtures, node and edge relations including indexes occupied 64,151,552 and 225,951,744 bytes respectively. Adding 100,000 vectors increased the database by approximately 124.8 MiB. These figures exclude external WAL and backups. Self-query correctness does not establish semantic recall, embedding training cost or correction quality on customer workloads.

## TICKET-215 — Sample application lifecycle

The [orders integration test](../backend/tests_integration/test_phase7.py) runs a FastAPI service on an ephemeral loopback TCP port. It retrieves the application's generated OpenAPI JSON. A test-only hostname resolver and HTTP transport route requests to that service without changing production host validation or contacting external services. The recovery provider is SCAP's deterministic mock LLM. The sample service itself validates payloads and saves actual order state.

1. Preview discovered one PUT operation without graph writes or upstream execution. Registration created the application, API and endpoint links.
2. A valid PUT saved customer 7 for order 41. The next request used the wrong field name, `customerId`, for order 42. The service returned HTTP 400.
3. SCAP identified `UNKNOWN_PARAMETER`. The scoped policy allowed the proposed rename to `customer_id`. Safety checks passed.
4. The service received the corrected field with the same value and correlation ID, returned HTTP 200 and stored customer 8 for order 42. The test verified all three recorded requests linked to the imported endpoint.
5. A duplicate correlation returned 409 without a fourth upstream call. A viewer in staging received 404 for both the execution and recovery node.
6. Playwright followed the imported application → API → endpoint → failure pattern → recovery case in the production Next.js build. The graph showed five nodes, four edges and an observed RESOLVED_BY link. The execution dialog showed the selected rename, memory miss, successful audit event and measured upstream times of 21.9 ms and 25.3 ms. The case was still PROPOSED. One successful retry does not verify long-term recovery knowledge.

## Regression, security and preservation

- The complete backend run passed **210 tests in 147.18 seconds**. This included migration round trips, 10,000 observations, scoped access and RLS, import safety, recovery policy, replay prevention, graph timeouts and the new orders lifecycle. One Starlette TestClient deprecation warning remains.
- Next.js production builds passed with the isolated test URL and again with normal settings. Browser diagnostics included a missing favicon and a CSS preload warning. Git whitespace checks passed.
- The original backend stayed ready. Its read-only validator confirmed revision 0006_catalog_imports, 19 scoped RLS policies, one application, four environments, 16 policies and 26 evaluation runs. No customer database migration, seed, restore or cleanup was performed. The temporary browser account, sample records, server processes and Docker QA project were removed.
- The work adds benchmark and test scripts and this audit. Production code and schema were unchanged. No live provider, third-party customer service or production load test was used. The measurements support retaining the current stack for the tested workload. Recheck concurrent and dense workloads with representative deployment traffic before promising a latency SLA.

## Reproduction

Use the existing backend test image and an isolated PostgreSQL 16 instance with the project extensions. Set APP_ENV to testing and LLM_PROVIDER to mock. Point both DATABASE_URL and DATABASE_URL_SYNC to the same disposable database, with their respective async and sync drivers. Use a fresh broker_test for the suite and mount the graph archive read-only at /fixtures/archive.zip. For both benchmarks use a separate fresh scap_phase7_test. The scripts intentionally leave fixtures in that disposable database for inspection and refuse a second seed.

```sh
# In the backend image with broker_test selected
alembic upgrade head
python -m pytest -p no:cacheprovider tests tests_integration -q --tb=short --durations=5

# In the backend image with scap_phase7_test selected
alembic upgrade head
python -m scripts.benchmark_phase7
python -m scripts.benchmark_phase7_vectors
```
