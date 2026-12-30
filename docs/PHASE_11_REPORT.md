# Phase 11 — Operator workflows and dashboards

The baseline was the Phase 10 checkpoint `c01071e`. The [frontend specification](FRONTEND_SPEC.md) already had a working graph explorer, execution history, imports, broker console, review widget, memory list and offline evaluations. The main gaps were navigation, administrative controls, drill-down views and a reliable distinction between requests and retries.

## Workflows

- Sign in at `/login` and select an assigned environment. Switching scopes remounts the workspace. Session credentials stay in memory. Refreshing a tab requires sign-in.
- The dashboard polls scoped operations every 30 seconds. Original requests count attempt one. Average attempts divide all recorded dispatches by originals. First-attempt success uses all originals, including pending ones. Recovery rates divide successful attempts by decisions ending in success, failure, terminal failure or rejection. Deterministic and model wins use selected candidate provenance. Escalation counts invocations per recovery attempt. Safety failures and rejected candidates may overlap. The graph overview supplies latency, memory reuse and failure clusters. Missing denominators display a dash.
- Search Requests, open the original request or its recovery, inspect structural edits, ranking, checks, model usage, linked graph evidence and memory, then filter Audit by correlation or event. Historical traces retain missing values when evidence was never recorded. The broker shows response metadata and trace links and omits raw upstream payloads.
- API details expose current endpoint versions, parameters and activation. Developers and admins can edit descriptions, enable or disable registrations and open a template in the broker. Fill path placeholders before dispatch. Headers, query and body use JSON objects.
- Reviewers and admins can inspect a pending item and record a decision with a note. The requester must supply the original fields to execute an approved retry. Promotion still requires an operator. The backend enforces scope, separation of duties and expiry.
- Admins can manage policy tiers and activation, merge or split patterns, see privileged audit events and retire memory. Policy mutations and API edits record actor and scope. Permanent prohibitions remain enforced. Read-only Settings exposes deployment limits and embedding freshness. Account provisioning and deployment configuration remain operator tasks.
- Evaluation lists paginated numeric summaries and labels offline simulations separately from provider proposals. Offline timings measure component work only.

## Verification and rollout

The final isolated PostgreSQL run applied migrations through 0007 and passed 251 tests, including the 10,000-record workload. One Starlette test client deprecation warning remains. The [Phase 11 integration test](../backend/tests_integration/test_phase11.py) covers policy restrictions, audit attribution, endpoint discovery, corrected execution counts, trace links, activation, evaluation history and cross-scope isolation.

The frontend production build and TypeScript check passed. The [Chrome smoke check](../frontend/checks/phase11.js) uses simulated API and health responses, automatic confirmation in the test page and no real credentials. It covers administrative actions, broker template validation, approvals, memory, evaluation, trace navigation, dashboard rates, mobile policy layout and viewer restrictions. Run a production build from the frontend directory and start it on 127.0.0.1 port 39219. In a second terminal from the same directory run the following with Playwright CLI available.

```sh
playwright-cli -s=scap11 open about:blank --browser=chrome
playwright-cli -s=scap11 run-code --filename=checks/phase11.js
playwright-cli -s=scap11 close
```

No Phase 11 schema change is required. The existing database stayed at 0006 with unchanged table counts and no user accounts. Settings reports freshness unavailable until the separate Phase 10 migration is deployed. No live account was created. Browser authentication against a provisioned deployment and live upstream or paid model calls remain outside this verification.
