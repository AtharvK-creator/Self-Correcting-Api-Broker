# SCAP pilot protocol

## Scope and authority

The local drill uses a generated operator and disposable PostgreSQL. A customer pilot needs an identified customer owner, a staging-only host allowlist, a named reviewer, a written test window and explicit consent for each class of write. Keep credentials in the customer's secret manager. Use synthetic or customer-approved de-identified inputs. Keep raw requests, tokens and responses out of the evaluation report. An operator who can stop the pilot must attend.

Before starting, agree on the target load, duration, latency limits, minimum verified recovery and precision, tolerated error rate, budget and rollback time. Record the release commit and image digests. Check the backup, rollback and alert path in [the runbook](PRODUCTION.md). Provision a separate app and staging environment. Use distinct developer and reviewer accounts. Disable provider calls by default and verify that no production credentials are available.

## Local rehearsal

From the repository root build both images using the [runbook](PRODUCTION.md). Run the following in a POSIX shell using a fresh project. Each run should have a unique project name. The graph archive used in local regression is optional. To include it, mount the authorized archive read-only at `/fixtures/archive.zip` in the test container.

```sh
set -eu
project="scap-pilot-$$"
docker compose -p "$project" -f docker-compose.test.yml up -d --wait db_test
trap 'docker compose -p "$project" -f docker-compose.test.yml down --volumes' EXIT
docker run --rm --network "${project}_default" -v "$PWD/backend:/app:ro" \
  -e APP_ENV=testing -e SECRET_KEY=integration-test-secret-key-32-chars-ok \
  -e LLM_PROVIDER=mock -e SCAP_SOAK=1 \
  -e DATABASE_URL=postgresql+asyncpg://broker_test:test_password_integration@db_test:5432/broker_test \
  -e DATABASE_URL_SYNC=postgresql://broker_test:test_password_integration@db_test:5432/broker_test \
  scap-backend:phase12 sh -ec 'alembic upgrade head && python -m pytest -p no:cacheprovider -s -q tests_integration/test_phase13.py'
python3 -B deploy/drill.py
```

The image tags above match the existing build instructions. Rebuild the current checkout before running. The drill stops only its temporary database and checks the API through HTTPS during and after the outage. The test output includes SCORE13 for the scenario matrix, SPLIT13 for held-out pairs and SOAK13 for latency and dispatch counts. Restrict retained logs to the test team.

## Optional provider evidence

Use `python -m scripts.run_real_llm_evaluations --help` from the backend directory to review the operator command. It accepts one provider and one to ten trials for each of five synthetic scenarios. No customer API, application database or training data is required. Use a separate testing configuration with APP_ENV=testing, LLM_ENABLED=true, the selected provider key, a temporary signing secret and dummy database URLs to satisfy common configuration validation. Do not use production settings.

Set a provider-side spending cap and a conservative LLM_CALL_UPPER_BOUND_USD covering the allowed input and output sizes. Ensure LLM_COST_BUDGET_USD_PER_REQUEST also covers that bound. The command rejects planned spend above the explicit run budget before constructing the SDK client. The reserve is an estimate based on operator input. Reconcile with the provider bill and obtain fresh approval for retries. Outstanding calls may still be billed after a timeout.

Only after written authorization, run the command below with the approved values. One trial makes five proposal requests. Preserve the exit status, model ID, errors, token counts, expected-action matches and flagged proposals. A provider returning a plausible proposal does not establish that the customer transaction succeeded.

```sh
python -m scripts.run_real_llm_evaluations --provider "$APPROVED_PROVIDER" --trials 1 --budget-usd "$APPROVED_TOTAL_USD" --allow-live
```

## Customer staging sequence

1. Have the customer label the expected business state, safe edits and recoverability before running. Separate development and holdout records by time and entity. Freeze the rubric and publish the split identifiers to the reviewer. Reject ambiguous or unlabeled records from accuracy scoring and report exclusions.
2. Begin with recovery disabled. Compare the same approved scenarios in independent scopes for ordinary client, static retry, deterministic rules, provider proposals if authorized, and SCAP. Use idempotent fixtures for automatic retries. Do not send multiple writes against a common live order. Restore clean fixture state between comparisons.
3. Populate memory using development cases only. Compare fresh and trained scopes against identical held-out inputs. For graph experiments, isolate exact memory, structural neighbors and vector-enabled retrieval on equivalent snapshots. Measure Recall@K and reciprocal rank only when the reviewer has independently labeled relevant cases.
4. Start with manual review. Verify an allowed correction, a rejection, expired approval, duplicate correlation and a failed dependency. Check the actual upstream state against the frozen expected result. Record a pending or ambiguous outcome separately until reconciled. Include a case where HTTP 200 contains a business error.
5. Ramp to the agreed request rate and hold it for the entire agreed window. Keep quotas enabled. Count throttles, failed attempts, retries, pending writes and duplicate effects. Measure throughput, end-to-end p50, p95, p99, queueing, database load and resource use. Verify on-call notifications outside the host.
6. Stop immediately for cross-scope data, an unauthorized write, sensitive data in logs, a duplicate business effect, false success, exhausted budget or loss of monitoring. Block ingress, disable automation and provider calls, preserve evidence and reconcile in-flight writes before recovery. Follow the rollback procedure and require a fresh review before resuming.

## Decision record

Use one record per release and customer scope. Missing evidence holds the release.

| Evidence | Required record |
| --- | --- |
| Authorization | Customer reference, operator, scope, host allowlist and approved time window |
| Version | Commit, image digests, migration, contract, graph snapshot, model and policy versions |
| Reproducibility | Frozen split, scenario counts, exclusions and independent labels |
| Correctness | Verified recoveries / recoverable failures, correct edits / executed edits, false successes, pending and duplicate outcomes |
| Safety | Unauthorized edits, isolation failures, redaction review, approval evidence and incident references |
| Operations | Target and actual sustained load, response times, errors, alert receipt and measured restore time |
| Provider | Approval or signed disabled-provider scope, reserved and billed amounts, tokens, errors and reviewed proposals |
| Decision | Pass or hold by criterion, exceptions, remediation owner, customer acceptance and separate security and operations sign-offs |

A release requires the agreed targets, zero unresolved unsafe or duplicate effects, no unverified success claims, and explicit reviewer approval. Local tests alone cannot authorize customer traffic.
