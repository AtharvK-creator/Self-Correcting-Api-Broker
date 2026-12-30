# Phase 8 recovery correctness and evaluation integrity

## Scope and preservation

The local branch `codex/phase8-baseline` at `b11700c` captures the pre-existing source, documentation, tests and Phase 6 screenshot. The changes are in the working tree. Compare the two local checkpoints with `git diff codex/phase8-baseline codex/phase8-complete`. Neither snapshot requires a branch switch or staging changes in the user's index. Ignored secrets and database files are outside these Git checkpoints.

No database migration, reseed, or backfill was needed. The existing database passed read-only validation with the same counts before and after testing, including one application, four environments, 16 policies and 26 evaluation runs. Readiness returned `ready`. Both disposable test projects were removed.

## Recovery behavior

- The broker keeps executable values local to the request. It applies the selected edit only in its declared location. Requests sent to the provider use structural context. Normalization masks nested credential fields and idempotency headers. HTTP client URL logging is suppressed at INFO. Production requires verified HTTPS and redirects are restricted to the same origin.
- The scoped API, method, path and current version select an imported contract. Exact paths take precedence. Ambiguous matches block automated corrections. Local references use the linked import or an ownership check for legacy imports. New imports retain supported constraints and hashed enum values. A unique required field with a matching spelling convention can produce a deterministic rename.
- Candidate ranking and the model gate use evidence for the specific correction. The graph signal uses confidence on a direct observed or verified resolution edge. The remaining signals cover historical successes, schema compatibility, classification confidence and proposal provenance. Model proposals receive a reliability discount. Repeated wins count for the same correction. Set `LLM_ENABLED=false` to disable provider escalation and provider evaluations. Production suppresses the mock recovery provider.
- Both attempts check HTTP status, explicit error envelopes and available JSON response schemas. An unverified initial 2xx stops automatic replay. HTTP 202 stays pending. Failed or pending corrected requests cannot create a recovery case. History shows the verification result, confidence signals and deterministic decision.
- Three existing fixtures now return a successful payload on their successful branch. Dedicated tests cover contradictory 2xx envelopes separately.

## Verification

A new disposable PostgreSQL 16 and pgvector database was migrated to head. The backend source and graph archive were mounted read-only. The full test command was `python -m pytest -p no:cacheprovider tests tests_integration -q --tb=short --durations=5`. All 227 tests passed in 118.27 seconds, including migration round trips, scoped graph and recovery workflows and 10,000 observations. One Starlette TestClient deprecation warning remains. The production Next.js build passed compilation, lint, type checking and static generation. Browser interactions were not retested in this phase.

The 17 new [unit](../backend/tests/test_phase8.py) and [integration](../backend/tests_integration/test_phase8.py) cases passed again after evaluation cleanup. An imported order schema recovered three requests. The first used an empty provider stub, the second ran with the provider disabled and the third skipped an enabled provider using prior wins. Canary credentials reached the network boundary on both attempts and were absent from the inspected records, trace and prompt. HTTPX request construction was also checked with a stubbed send method. A separate provider stub verified 25 trials and token accounting. No paid provider calls were made.

## How to interpret the results

Offline B0, B1, B2, B3 and P1 runs use five fixtures with three recoverable scenarios. They recovered 0, 1, 1, 1 and 1 respectively. Only the transient throttle cleared under the tested retry policies. The POST rename lacks an idempotency guarantee and the price requires an unsupported transformation. P1 uses rules, safety checks and mock fallback. These timings exclude live traffic, retrieval and memory. The optional provider evaluation measures expected action matches and fixture-specific flags. It never executes those proposals upstream. Existing runs retain their original data and are labeled as legacy when their measurement mode is unknown.

Contract verification covers a bounded JSON subset. Other media types, arbitrary business rules and asynchronous completion require service-specific checks. Existing imports can use only the constraints they retained. Success on a service without a response schema depends on status and recognized error markers. This phase does not establish production traffic performance, live provider accuracy, crash-safe replay, or end-to-end approval execution.
