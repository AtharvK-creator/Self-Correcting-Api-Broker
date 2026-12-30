# Phase 15 — Recovery correctness and operational resilience

Local engineering verification against the [Phase 14 baseline](PHASE_14_REPORT.md), commit `49d199d`. The [release hold](PILOT.md) continues. All upstream scenarios were controlled, with mock or disabled model providers. No large dataset ingestion, external embedding training, provider purchases or external deployment.

## Acceptance and implementation

| Ticket | Result | Evidence and boundaries |
| --- | --- | --- |
| P15-01 | Implemented | [Contract verification](../backend/app/broker/contracts.py) checks negative acknowledgements, pending states, response schema and optional version-specific rules. An empty or generic acknowledgement by itself cannot verify a write. |
| P15-02 | Implemented | [Reconciliation](../backend/app/api/v1/operations.py) joins original and corrected reservations with scoped observations. Interrupted calls surface after a grace period. Independent manual decisions require an evidence UUID. Competing decisions serialize. No replay or mutation of the old reservation. |
| P15-03 | Implemented | Pending observations persist across sessions. A reviewer can request a bounded status GET or confirm manually. Mismatched correlation, missing rules and stale versions cannot confirm success. Expiration escalates to manual review. |
| P15-04 | Implemented | [Retry controls](../backend/app/broker/resilience.py) handle seconds and HTTP dates, bounded exponential delays with jitter, per-API rolling correction budget, provider and upstream deadlines. Two upstream attempts maximum per execution. |
| P15-05 | Implemented | Scoped audit-backed breaker, cooldown, serialized probe and recovery. Two concurrent clients competed for one probe during the test. |
| P15-06 | Implemented | The [recovery pipeline](../backend/app/recovery/orchestrator.py) credits only verified corrected responses. Negative, pending, ambiguous and manual decisions earn no positive memory. Confirmed asynchronous operations close the queue entry without retroactively promoting a case. |
| P15-07 | Implemented | Abstain on a 503 with no usable retry window, excessive delays, exhausted budgets and ambiguous non-idempotent writes. Transient failures may only replay the original payload. Order precision improved with the same seven wins. |
| P15-08 | Implemented | [Dashboard queue](../frontend/src/app/operations/page.tsx) includes pending, uncertain and expired attempts, evidence references and role-aware review. The overview counts open operations. Historical request and attempt records retain their original outcomes. |
| P15-09 | Implemented | [Fault tests](../backend/tests_integration/test_phase15.py) interrupt both dispatch stages, block duplicate correlations, race reviewers, expire pending jobs, simulate upstream outage and test evidence isolation. A separate drill stops a disposable database. |
| P15-10 | Implemented | [160 controlled scenarios](../backend/tests_integration/resilience_cases.py), [authenticated runner](../backend/tests_integration/test_resilience_matrix.py) and [reusable schema](../backend/app/evaluation/scenarios.py). |

## Measured results

The original 15 order fixtures and their labels were retained. The synthetic scope allows integer correction. The original deterministic baseline still recovered 5/7. SCAP recovered **7/7** with nine corrections versus ten previously, raising verified outcomes per executed correction from **70% to 77.8%**. The pending response and false acknowledgement both remain outside verified wins. Mock invocations fell from ten to six. The original mixed matrix measured 1,238.14 ms p95 including delays. The new conservative 503 policy can miss a transient service that supplies no retry hint.

| New category | Cases | Verified recoveries | No second dispatch |
| --- | ---: | ---: | ---: |
| Parameter mismatches | 16 | 16 | 0 |
| Integer type mismatches | 16 | 16 | 0 |
| Invalid schema | 16 | 0 | 16 |
| Rate limits | 16 | 15 | 1 |
| Timeout and connection failures | 16 | 8 | 8 |
| Authentication and permission failures | 16 | 0 | 16 |
| Business failures | 16 | 0 | 16 |
| Graph transfer with independent review | 16 | 16 | 0 |
| Unrecoverable failures | 16 | 0 | 16 |
| Ambiguous or unsafe conversions | 16 | 0 | 16 |
| **Total** | **160** | **71** | **89** |

All 160 outcomes matched the labels over 231 upstream dispatches. No false verified successes or unsafe automatic second attempts were observed in this matrix. Expected outcomes and exact outgoing bodies, methods, paths, query parameters and dispatch counts are checked. The 16 graph cases use four aliases and four held-out profile shapes on one endpoint. Twenty synthetic development requests establish graph evidence before measurement. A mock teacher is disabled for the measured transfers. The graph fixture allows 36 corrections in a minute to fit setup and measurement. Default budget behavior is tested separately.

These are variations of a synthetic order contract, not 160 independent API integrations. The matrix deliberately supplies good second responses for intended corrections. It measures action selection and wire correctness. Use the original benchmark and fault tests for unsuccessful second responses. Independent labels and cross-API generalization remain future work.

The sustained test passed in 120.27 seconds with 122 requests, 183 upstream dispatches, 61 verified corrections, two mock calls and exactly one save per order. Normal p95 was 57.80 ms and recovered p95 was 150.73 ms. Each path had 61 observations. Local contention varied. No production latency or throughput guarantee follows from this run.

## Regression record

| Check | Result |
| --- | --- |
| Full backend unit and integration suite on a fresh disposable PostgreSQL database | 339 passed in 208.92 s. Only the opt-in sustained workload skipped. Includes migration round trip, 10,000-pattern workload and existing read-only graph archive regression. |
| Separate run with sustained workload, original benchmark and ten new category tests | 12 passed in 176.05 s. Results overlap the full suite. |
| Migration integrity script | Passed on populated disposable data at 0007 and development data at 0006. |
| Deployment unit tests | 6 passed. |
| Frontend | TypeScript passed. Next production build passed with 18 pages. Headless Chrome smoke checks passed for a viewer and a reviewer using the current build and simulated API responses. |
| Local HTTPS and recovery drill | Passed runtime permissions, upgrade, monitoring, database outage, reconnection, populated-target refusal, corrupt archive rejection and restore to a new cluster. The drill used the current backend over cached Phase 13 dependencies and the drill's cached Phase 12 login UI. The new UI was checked separately. |

### Failures encountered and remaining limits

1. The first full run had 332 passes, two failures and one skip. The old policy test treated an empty HTTP 200 as verified. It now explicitly requires failure for that payload and separately checks success with positive evidence. The graph exercise exhausted the API budget on its eleventh measured transfer. The fixture now grants exactly 36 corrections. A separate test verifies the production default and API isolation.
2. A sustained run reached the rolling limit just before a slot expired. A bounded wait before serialized admission fixed the boundary condition. Its first aggregate query lacked an explicit SQLAlchemy table and caused eight focused failures. The query now names the audit table. The clean runs above include the fix.
3. A browser check used an exact label locator that did not match the nested select. Targeting the outcome select by name passed. No unresolved failures remain in the executed checks.

All ten tickets meet the controlled local scope. No autonomous status scheduler, external evidence validation, production traffic test or combined current UI and backend browser journey was demonstrated. Crash simulation injects exceptions after reservation and tests fresh sessions, without killing a host during a real write. The local pass does not establish exactly-once execution by an external API. A conservative unconfirmed outcome can require manual review even for successful operations.

The development revision remained `0006_catalog_imports`. All 24 checked table counts matched before and after, including one application, four environments, 16 policies and 26 evaluation runs. Readiness passed. No development migrations were run. The disposable test projects and drill clusters were removed. The original branch and index were left in place.

### Reproduction

Use separate disposable projects following the [local protocol](PILOT.md#local-rehearsal) with the cached Phase 13 backend dependencies and current backend mounted read-only. Mount the existing graph archive read-only for full regression. Require the testing environment, mock provider and a fresh broker_test database. After upgrading only the disposable database, run the following inside the container, using another fresh project for the final command.

```sh
python -m pytest -p no:cacheprovider tests tests_integration -q --tb=short --durations=4
python scripts/validate_v2_migration.py
SCAP_SOAK=1 python -m pytest -s -p no:cacheprovider -q tests_integration/test_phase13.py::test_benchmark tests_integration/test_phase13.py::test_sustained tests_integration/test_resilience_matrix.py
```

Run `python -B -m unittest discover -s deploy` from the root and `npm run type-check -- --incremental false` and `npm run build` in frontend with telemetry disabled. For the local drill overlay the backend app directory onto the cached backend image, tag it `scap-backend:phase15-qa` and run `SCAP_DRILL_API_TAG=phase15-qa python -B deploy/drill.py` with the locally cached service images.

## Operator notes

- Open Reconciliation to review an item. Inspect authoritative upstream evidence first. A different reviewer or administrator can record the UUID of an evidence record and choose confirmed success, confirmed failure or still unresolved. SCAP validates the reference format only. Never put raw personal information or credentials in the reference. No decision retries the write or releases a duplicate key.
- The default dispatch grace period is 75 seconds. Pending items expire after 24 hours. State is computed from the insert-only ledger at read time. The dashboard refreshes every 30 seconds. Polling is operator-triggered, with a minimum interval of the larger of 30 seconds or the upstream timeout plus one second. No recurring network job is enabled.
- Configure `VERIFICATION_RULES` as JSON keyed by the active ApiVersion UUID. An example follows. Replace the example key only in a disposable environment. Success requires every configured field to match with the exact type. Any failure match vetoes success. The status endpoint must be a relative registered-origin path ending in the correlation placeholder. A status response must return the matching top-level `correlation_id` and the configured conditions. No user credentials or arbitrary upstream-provided callback addresses are forwarded. Use manual evidence if authenticated status access is required.

```json
{
  "00000000-0000-0000-0000-000000000001": {
    "success": {"receipt.complete": true},
    "failure": {"receipt.rejected": true},
    "status_path": "/jobs/{correlation_id}"
  }
}
```

- Without a custom rule, positive acknowledgements or a supported response schema provide evidence. They cannot independently prove a remote side effect. Configure explicit predicates for sensitive operations. An unconfirmed response enters review.
- Default breaker threshold is six consecutive upstream failures, including transport errors, 429 and server errors. Cooldown is 30 seconds. The request deadline is 65 seconds for provider and upstream work, with the existing individual timeouts. Database and HTTP server scheduling can add time. Retry waits above five seconds are deferred without an automatic background replay. The per-API budget is 30 corrections per rolling minute. A request near the boundary can wait up to half a second before the serialized quota check.

## Phase 16 handoff

`ingest(records, limit=500)` streams mappings or JSONL text from a caller-supplied iterable. The version is `scap.scenario.v1`. Each row specifies source, split, contract, category, method, relative path, query, body, first reply, optional expected corrected body and second reply, review flag and outcome. Invalid rows, duplicates, excessive sizes, unrecognized fields and limit violations raise errors. The interface neither dispatches nor persists requests. Sanitize future inputs before ingestion and separate development from held-out evaluation. Use `Scenario.model_json_schema()` for the machine-readable schema.

From the backend directory, the following emits the small deterministic fixture to standard output. No output file is needed for the tests.

```sh
python -B -c 'from tests_integration.resilience_cases import cases; [print(row.model_dump_json()) for row in cases()]'
```
