# SCAP 2.0 Phase 4 — Bounded graph retrieval

## Roadmap audit

| Requirement | Before Phase 4 | Delivered |
|---|---|---|
| TICKET-208, blueprint §3 | PostgreSQL enumerated paths recursively and applied an outer node limit. The fallback could include bare frontier targets. | One PostgreSQL snapshot with a bounded CTE for each requested level, a portable reference implementation, a NetworkX adapter and explicit cutoffs. |
| TICKET-209, blueprint §10.2 | Authenticated node lookup and search | Authenticated overview and neighborhood endpoints with progressive expansion, live pattern statistics and recovery evidence. |
| Handover performance validation | Prior benchmarks covered a different traversal contract | Reproducible graph benchmark, full archive topology, concurrency, RLS and timeout tests. |

No schema migration was needed. The existing application database stayed at 0005_scope_isolation. Its original-data checksum matched the Phase 3 value. No fixture, user or graph data was written there. The existing developer checkout and its pending changes were preserved.

## API guide

Both routes require a bearer token. Use the account default or an authorized X-Application-ID and X-Environment-ID header pair. Optional application_id and environment_id query parameters must match the active scope. A mismatch or missing root returns 404. Invalid bounds return 422. A canceled PostgreSQL graph query returns 504.

- `GET /api/v1/graph/overview` returns the selected environment, active registered API and endpoint totals, a separate observed endpoint count and active pattern totals. Clusters group active patterns by failure class, show up to three API names ranked by pattern count and count the original failure events in the past 24 hours, including historical links to merged patterns.
- `GET /api/v1/graph/neighborhood/{node_id}?max_depth=3&max_frontier=25&max_nodes=100` retrieves outgoing relationships. Use a graph node UUID from graph search or from an earlier slice. For instance, expand an endpoint to see AFFECTS links and then expand the returned pattern to see RESOLVED_BY links. Node attributes are selected from current pattern and case records. Corrections, raw event payloads and arbitrary graph attributes are excluded.
- To expand another branch, make the returned node the new root. For the next group of siblings use the same root, max_depth=1 and after set to the prior next_after UUID. Stop when next_after is null. A cursor is an ordering key, and each request reads a new snapshot.
- The original node detail endpoint returns up to 500 outgoing edges with an is_truncated flag. The original search endpoint now orders by node UUID. The public NetworkX adapter remains a DiGraph for compatibility. The REST edge list preserves different relationship types between the same pair.

| Parameter | Default | API range |
|---|---:|---:|
| max_depth | 2 | 1–3 |
| max_frontier | 25 | 5–50 |
| max_nodes | 50 | 10–100 |
| max_edges | 500 | 1–500 |

The internal service also permits depth zero and a fourth level for the convergence test. It caps the node budget at 250. PostgreSQL uses a transaction-local two-second statement timeout. The scope setup combines environment validation, the restricted role and graph timeout in one round trip. The ASGI middleware handles headers directly while preserving bearer checks, rate limiting, CORS and correlation IDs.

## Bounds and interpretation

At each level, distinct outgoing targets from the previous frontier are ordered by UUID, excluding already visited nodes. A window counts eligible targets. Only the first min(frontier budget, remaining node budget) enter the next level. No path arrays are generated. Edge output requires two selected endpoints and uses one additional probe row to detect overflow.

The maximum materialized traversal set is min(max_nodes, 1 + max_depth × max_frontier), including the root. This bounds expansion and the returned graph. PostgreSQL still scans, groups and sorts candidates to compute exact overflow. A 25-node frontier does not imply only 25 index entries are read.

- level_sizes includes the root. frontier_overflow_count sums distinct candidates discarded at each attempted level. It cannot count descendants of branches never explored.
- is_truncated and truncation_reasons distinguish node, frontier, edge and depth cuts. truncated_at_depth is the first omitted node depth or the source depth of the first omitted edge. A boundary probe ignores cycles back to selected nodes.
- execution_time_ms measures neighborhood service work through response preparation. Use the benchmark for full request timings.

## Performance measurements

PostgreSQL 16 with pgvector, scoped viewer credentials and RLS. Five warmups, then 60 requests per topology. Values below are local measurements in milliseconds. ASGI includes authentication, DB access, graph construction and response serialization. The additional loopback test includes HTTP and TCP on the same host.

**High fan-out acceptance** — 1,000 children, depth 3, width 25, node limit 100. EXPLAIN ANALYZE showed 1 root and 25 child rows across materialized levels, below the 75 non-root expansion budget. The response reported 975 discarded children. Loopback HTTP P50 was 6.185 ms and P95 was 8.154 ms, under the 10 ms target. This is a local benchmark, not a deployment SLA.

| Topology | Materialized levels | Edges sent | SQL P95 | SQL + fetch P95 | NetworkX P95 | ASGI P50 | ASGI P95 | Requests/s |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Fan-out | 1 / 25 | 25 | 1.207 | 1.488 | 0.069 | 4.628 | 6.618 | 204.0 |
| 100 nodes, 2,500 cyclic edges | 1 / 25 / 25 / 25 | 500 | 2.323 | 3.312 | 0.442 | 8.394 | 16.108 | 104.1 |
| Ten converging paths | 1 / 10 / 10 / 10 / 1 | 40 | 0.823 | 1.188 | 0.069 | 4.155 | 5.230 | 227.0 |
| 10,000 nodes, 50,000 edges, 100,000 events | 1 / 22 / 25 / 25 | 89 | 0.925 | 1.455 | 0.118 | 5.515 | 7.074 | 174.0 |
| Archive, busiest root | 1 / 25 / 25 / 25 | 500 | 8.735 | 9.214 | 0.467 | 14.197 | 15.978 | 69.6 |

The convergence service test uses four levels. HTTP stays at three. SQL timing uses ten EXPLAIN ANALYZE samples. SQL plus fetch includes driver transfer and decoding. Wire time was not isolated. NetworkX adapter timing is separate from the REST path. The warm runs recorded zero temporary block writes, 246–11,677 shared block hits and 0–384 KiB process RSS deltas. These are sampled deltas, not peak memory.

Four simultaneous readers and five committed evidence updates on the large fixture produced 20 successful requests at 121.4 requests/s and 81.708 ms P95 including connection startup. Dense and concurrent workloads remain slower than the high fan-out target.

The archive run combined both JSON files from archive.zip, collapsing 1,355,088 directed observations into 31,278 distinct pairs across 1,640 pseudonymized nodes. Maximum distinct outdegree was 581. The benchmark tests topology only. It infers no recovery outcomes or real ownership from those logs.

## Regression results

The final run passed all 159 tests in 124.02 seconds, including the 10,000-observation regression, migration checks, cross-scope tests, graph paging, level and edge budgets, blocked statement recovery and middleware checks. A Starlette TestClient deprecation warning remains. The blocked read returned HTTP 504 and the following request succeeded. The running local service returned ready, exposed both OpenAPI paths and rejected anonymous graph access with 401.

## Reproduction

Use a disposable PostgreSQL container with the project extensions. Run the backend suite against broker_test with APP_ENV=testing, LLM_PROVIDER=mock and the archive mounted read-only at /fixtures/archive.zip. Run the benchmark in a separate fresh database named scap_phase4_test. Set both backend database URLs accordingly before migrating that database. The benchmark seeds persistent fixtures there and refuses other database names.

```sh
# Test database broker_test
python -m pytest tests tests_integration -q --tb=short

# Separate benchmark database scap_phase4_test
alembic upgrade head
python -m scripts.benchmark_phase4 --loopback
python -m scripts.benchmark_phase4 --reuse --loopback
```

The benchmark uses the local backend event loop and a loopback-only listener with TCP_NODELAY. Reuse is intended for the same test session because the 24-hour fixture ages. Removing the disposable project removes the generated data. No live upstream service or LLM is required.
