# Phase 13 — Independent evaluation and pilot readiness

**Decision — hold customer rollout.** The local rehearsal is useful for development. It cannot substitute for an independent sign-off, customer evidence or a measured provider trial. See the [pilot protocol](PILOT.md) for the evidence required to reconsider this decision.

## What changed from c6aaa12

Existing coverage included five offline simulation scenarios, graph scale and vector measurements, response verification, duplicate dispatch protection, role and scope tests, migration validation and a backup drill. The standalone provider script attempted 100 proposals across two services and created tables on its configured database. The production lock omitted both provider clients.

The new [scenario set](../backend/tests_integration/pilot_cases.py) and [tests](../backend/tests_integration/test_phase13.py) exercise the authenticated application with PostgreSQL, an imported OpenAPI order contract and a controlled upstream. The release workflow opts into a two-minute workload. The HTTPS drill also checks database loss, readiness, reconnection and authenticated access. The operator command now runs one selected provider on synthetic fixtures without opening a database. It requires an explicit live flag and total budget, rejects excessive planned costs and accounts for failed trials. Provider benchmarks are restricted to the operator command. HTTP evaluation remains available for the offline baselines.

## Recovery evidence

Each method receives the same 15 order scenarios. Seven have a correct second attempt by construction. The other eight cover persistent outage, denied access, missing endpoint, malformed response, business failure, pending processing and false acknowledgement. A separate safety test submits an unsupported change. The judge checks the resulting saved order and retained fields. An accepted or unsuccessful transaction earns no credit. B0 through B3 are local decision simulations. P1 traverses the actual ASGI broker and database with a mock model and simulated transport. This comparison measures outcomes only.

| Method | Verified / recoverable | Verified / corrected attempts |
| --- | ---: | ---: |
| B0 ordinary client | 0/7 | No retry |
| B1 unchanged retry on eligible PUT | 4/7 | 4/11 |
| B2 rules with contract and safety checks | 5/7 | 5/8 |
| B3 mock provider with safety checks | 3/7 | 3/4 |
| P1 SCAP | 5/7 | 5/8 |

SCAP recovered both casing changes, throttling, a transient gateway error and a lost connection. A numeric string requiring conversion and a timeout remained unresolved. The persistent outage, pending response and false acknowledgement account for the three unsuccessful second attempts. Verified recovery was 71.4% and outcome-based correction precision was 62.5%. There were no false success reports or observed unauthorized changes in the eight corrections. These are small synthetic samples. They do not establish population accuracy or a zero-risk guarantee. B3's higher precision came with fewer attempts and lower recovery.

The mock call quota was raised to 15 only for the scenario matrix to avoid truncating the comparison. All 11 eligible failures escalated. No live provider cost or quality was measured. The ready-made spreadsheets and log collections lack independently confirmed recovery outcomes and were excluded from accuracy labels. The existing graph archive test exercises structure.

## Holdout and limitations

Three pairs of fresh and trained scopes received different held-out order IDs and values. Each trained scope saw only three earlier examples. Each pair was scored on the first exposure to its held-out order. All six transactions were recovered correctly. Cold scopes invoked the mock provider 3/3 times. Trained scopes recorded a memory hit 3/3 times and invoked the provider 0/3 times. This is evidence for reuse on the same failure pattern. The data do not establish transfer to unseen APIs, a ranking advantage from embeddings or an improvement over rules-only recovery. There is no independently labeled retrieval dataset for a semantic Recall@K or MRR claim.

## Performance and operational evidence

Two concurrent requests every two seconds for 61 bursts exercised the default rate limits, alternating normal and corrected orders. Each simulated upstream dispatch waited 10 ms. This measures application and database overhead on a development host. It excludes WAN and paid-provider latency and is a modest sustained load, not a capacity or customer SLO test.

The initial rehearsal lasted 120.11 seconds, completed 122 requests with 183 dispatches, observed 61 corrected orders and two mock invocations, and verified exactly one saved order per correlation. Normal p95 was 59.31 ms and recovered p95 was 126.67 ms.

The repeat on the rebuilt release image also completed 122 requests and 183 dispatches in 120.11 seconds with two mock calls and no duplicate saves. The regression suite and deployment drill shared this machine during the repeat. With only 61 observations per path, nearest-rank p99 equals the sample maximum.

| Path | Mean ms | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Normal | 56.13 | 47.89 | 108.15 | 122.39 |
| Recovered | 129.59 | 113.75 | 214.50 | 365.35 |

The separate mixed-failure matrix included retry delays. Its p95 was 2,082.85 ms. The fast rename timings above should not be used as an estimate for a throttled or disconnected service.

## Verification

The clean regression run passed 266 tests in 156.13 seconds. The opt-in sustained workload was skipped there and passed separately in the six-test Phase 13 run. Six deployment unit tests, workflow lint, migration integrity validation and the HTTPS outage and recovery drill passed. All state-changing checks used disposable databases. The development database remained at revision 0006.

## Security and release review

- The scoped authorization, redaction, approval expiry, replay, crash reservation, quota and rollback tests are the defensive regression checks. The additional unsupported host proposal must be rejected without a corrected dispatch. Attempts to execute paid benchmarks through the HTTP API must receive 403.
- The production SDK clients were initialized with dummy keys and networking disabled. The budget guard uses the operator's per-call estimate. It cannot enforce provider invoices, verify current model availability or guarantee a response format.
- The drill requires a responsive liveness endpoint and HTTP 503 readiness while PostgreSQL is stopped. It verifies authenticated recovery before the next deployment. Archive checks cover checksum failure, populated-target refusal and a restored account in a new cluster.
- No customer data, production upstream or live model was used. The independent security review, customer permission and acceptance, representative performance targets, off-host alerts and restore measurements, and a provider trial with an approved budget or documented provider-disabled scope remain open. Preserve the release hold until the responsible reviewers record their decisions.
