# Phase 14 — Local recovery and evaluation

[Phase 13](PHASE_13_REPORT.md) found two missed recoveries and limited evidence about graph transfer and coverage across APIs. This work addresses those four gaps using synthetic data, a mock model and disposable PostgreSQL databases. The release hold remains in place.

## Recovery behavior

1. **Integer conversion.** For schema or parameter failures, SCAP can convert canonical decimal strings in top-level JSON fields declared as integers. It requires a single active contract and a valid resulting request. Leading zeros, decimals, unsafe integers, sensitive fields and out-of-contract results are rejected. Proposals store the operation and field names. Approval execution checks the original request and reevaluates the conversion. Existing scopes default to review for `normalize_field_type`. The benchmark explicitly grants `AUTO_ELIGIBLE` for that action in its test scope.
2. **Timeouts.** SCAP can retry an identical request after a delay under the existing retry policy and attempt limit. The method or registered endpoint must allow idempotent replay. An idempotency key alone is insufficient. An ambiguous write stops with an audit event. A repeated timeout remains a failure.
3. **Graph suggestions.** The broker filters scoped evidence for applicable operations before selecting three suggestions. It ranks using verified support, failures, confidence and comparable vector similarity when available. Suggestions require review. On four held-out request shapes with the model disabled, the same cases yielded 0/4 recoveries with graph lookup disabled and 4/4 after review with lookup enabled. The test includes competing inapplicable suggestions. This measures transfer within an endpoint and does not isolate embedding quality.
4. **Broader evaluation.** A second fixture covers inventory reads and writes with multiple integer fields, enum and range constraints, ambiguous inputs, timeouts and unusable responses. Tests check the outgoing payload, dispatch count and reported outcome.

## Controlled results

| Scenario set | Verified / recoverable | Verified / second attempts |
| --- | ---: | ---: |
| Original orders, Phase 13 | 5/7 | 5/8 |
| Same orders, Phase 14 | 7/7 | 7/10 |
| New inventory, Phase 14 | 5/5 | 5/8 |

On the original cases, verified recovery rose from 71.4% to 100% and correction precision from 62.5% to 70%. The persistent outage, pending response and false acknowledgement still earned no credit. The new fixtures are controlled examples with known outcomes. Neither the combined sample nor the graph comparison establishes real-world accuracy or superiority over all rules-based systems.

## Local verification

The full backend suite passed 296 tests in 150.32 seconds. The one skipped sustained test passed in the separate 36-test focused run. Over 120.09 seconds, 122 requests produced 183 dispatches with no duplicate saves. Normal p95 was 82.59 ms and recovered p95 was 189.49 ms on the simulated order workload. The mixed order scenarios included retry delays and reached 2,085.17 ms p95. These are local measurements under concurrent test load.

Migration validation, six deployment unit tests, frontend type checking and the frontend build passed. Development readiness passed with the original row counts and revision `0006_catalog_imports`.

## Reproduction

Use the disposable database and mock environment in the [local rehearsal](PILOT.md#local-rehearsal) with the cached `scap-backend:phase13` image and current backend mounted read-only. Use a fresh test project per run. After migrating the disposable database, run the following inside the test container.

```sh
SCAP_SOAK=1 python -m pytest -p no:cacheprovider -s -q tests/test_phase14.py tests_integration/test_phase14.py tests_integration/test_inventory_benchmark.py tests_integration/test_phase13.py
```

For full regression, use a separate fresh test project with the graph archive mounted as described in the protocol. Run `python -m pytest -p no:cacheprovider -q tests tests_integration` and `python scripts/validate_v2_migration.py`. The sustained workload runs separately above. No changes to development data, migrations or credentials are required.
