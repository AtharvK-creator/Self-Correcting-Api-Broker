# Phase 6 — Graph dashboard, execution flows and history

[SCAP 2.0 roadmap](SCAP_2.0_FINAL_ARCHITECTURE_BLUEPRINT.md) · Sections 10 and 11 · Tickets 212 and 213

## Starting point

Phase 4 provided scoped node lookup, search, overview and bounded outgoing graph traversal. Phase 5 added catalog links. The dashboard had summary metrics and the graph page displayed a UUID lookup as JSON. The broker already recorded original and corrected requests, classifications, proposals, attempts, approvals and audit events.

## What changed

| Requirement | Implementation |
| --- | --- |
| TICKET-212 | Cytoscape.js 3.33.1 canvas on `/dashboard` and `/graph`, force-directed initial layout, drag, zoom, pan, fit, rearrange, progressive expansion and collapse |
| TICKET-213 | Node drawer with metadata, seven UTC days of failure counts, linked cases, recent requests and evidence. Execution dialog with recorded stages, measured latency, original and corrected results, safety decisions, approvals, case maturity and audit IDs |
| Investigation | Search by node label or UUID, choose a node by keyboard, focus a new root, follow visible links and select a failure cluster. The application and environment switcher remounts the view. |
| History | Search by API name, failure class, outcome, candidate action, correlation or pattern ID. Filter by period, candidate confidence and recovery attempts. Pages contain up to 20 original executions. |
| Analytics | Catalog totals, active and newly seen patterns, failure cluster distribution, unsuccessful recoveries, mean duration of completed recovery attempts, approval and rejection events, attempts without model invocation and case reuse totals |

## Operating the graph

Start from the application node. Choose **Load more** for another 25 direct children, or select a child and choose **Expand** for its outgoing neighborhood. **Collapse** removes a branch while retaining shared nodes reachable through another loaded branch. **Focus here** starts a fresh view. Graph requests use depth one and the server's sibling cursor. A partial graph indicator flags pending sibling pages or edge limits. The inspector also reports depth limits.

The client limits each view to 500 nodes. Edge creation time and confidence filters apply to loaded relationships. The history controls filter server-side execution records separately. Failure cluster selection opens the first matching pattern and filters history by class. The picker lists up to 100 search matches. Catalog imports, observed relationships, inferred relationships and unverified links retain their recorded origin or verification state. The graph does not invent causal connections.

## Data contracts

All paths below are authenticated GET requests under `/api/v1/graph`. Existing scope checks, database row security and graph query timeout apply.

| Path | Data |
| --- | --- |
| `overview` | Scoped analytics and clusters |
| `neighborhood/{node_id}?max_depth=1&include_evidence=true` | Optional relationship ID, confidence, origin, creation time and verification alongside weight and evidence count |
| `inspect/{node_id}` | Node creation time, daily failure counts, up to ten linked cases and eight recent requests |
| `executions` | History with optional `q`, `failure_class`, `hours`, `confidence`, `corrections` and `offset` |
| `executions/{correlation_id}` | Up to two upstream attempts, recovery result, up to 50 proposals and 100 audit references |

The trace excludes raw request bodies, URLs, correction values, provider explanations and free-text safety details. It uses action types, ranks and known failed checks to explain decisions. New broker observations store the recovery mode. New recovery runs audit memory hits and misses. Older records are not backfilled. Missing evidence is shown as unavailable. Current case maturity can change after the execution. Only recorded upstream latencies and overall recovery duration are timed.

## Validation

- A clean isolated PostgreSQL/pgvector database was migrated to the existing head. The backend suite passed **209 tests in 138.85 seconds** including the 10,000-observation test and migration round trip. One Starlette TestClient deprecation warning remains.
- [Phase 6 integration tests](../backend/tests_integration/test_phase6.py) cover cross-application and environment isolation, tracing a successful correction, secret exclusion, approval and blocked proposal evidence, pagination, confidence and history filters, and disabled recovery.
- TypeScript, the production Next.js build and `git diff --check` passed. The final build uses normal project settings.
- Playwright with Chrome exercised the production frontend against a loopback-only test backend. The original 400 response took 10 ms and the corrected 200 response took 20 ms in the mock fixture. The modal showed the selected parameter rename, safety decision and audit references. Checked both routes, case navigation, confidence filtering, action search, collapse and re-expansion. Browser diagnostics included CSS preload warnings and a missing favicon on the first run.
- The historical test capture (retained locally) shows synthetic QA data. No demo account or graph data was written to the existing database.

### Rendering target

The QA graph used one application and 99 direct children. The first request loaded 26 nodes including the root. Three cursor requests brought the view to 100 distinct positions and 99 edges. An 80% confidence filter reduced the view to 67 nodes. Collapse returned it to one node.

Chrome ran three four-second trials on the production build with an 861 × 540 CSS pixel canvas. On each animation frame the test varied zoom by up to 9% and pan by up to 40 horizontal and 20 vertical pixels. The rate is the number of intervals between Cytoscape render events divided by elapsed time between the first and last events.

| Trial | Render events | Rate per second | 95th percentile interval |
| --- | ---: | ---: | ---: |
| 1 | 577 | 144.65 | 7.5 ms |
| 2 | 578 | 144.37 | 7.1 ms |
| 3 | 578 | 144.37 | 7.1 ms |

This exceeds the 60 FPS target for the measured interaction. The measurement covers renderer callbacks on this machine. It does not measure physical display presentation, initial layout, network latency or dense graph performance. Larger scale tests belong to Phase 7.

## Preservation

No migration, reset, backfill or database restore was needed. Both isolated Docker projects and the temporary web servers were removed. The original database validator passed with one application, four environments, 16 policies and 26 evaluation runs. The existing backend reported ready and published all seven graph routes. The local database still has no users or graph nodes. See [account provisioning](PHASE_3_REPORT.md) and [catalog import](PHASE_5_REPORT.md) for first use.
