# SCAB 2.0 — Self-Correcting API Broker

[![MIT License](https://img.shields.io/badge/license-MIT-2ca58d)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1)
![Next.js 15](https://img.shields.io/badge/Next.js-15-222222)

**Release 2.0.0** · Built by [Atharv Kulkarni](https://github.com/AtharvK-creator)

SCAB intercepts failed API requests, evaluates possible repairs against an explicit contract and checks the outcome of a permitted second attempt. The operator console shows what changed, which evidence supported the decision and when the broker stopped.

![SCAB dashboard showing request outcomes in the local synthetic workshop](docs/screenshots/01_overview.png)

## When should a broker try again?

If a receipt is invalid or incomplete, use the correlation ID to [reconcile the upstream outcome](docs/RESPONSE_VERIFICATION.md) before retrying.

A workshop submits `{"picks":"14"}`. The API rejects the quoted count. Can a broker safely turn it into an integer? And if the first request timed out after committing a write, should the broker send anything at all?

SCAB uses the registered API contract, scoped recovery history and explicit safety checks to decide whether one more call is justified. **Two upstream calls maximum, including the original.** An uncertain write can stay pending for reconciliation.

[Run the workshop](#run-the-workshop) · [Architecture](docs/architecture/) · [Research evidence](docs/SCAB_RESEARCH_SUMMARY.md) · [Documentation](docs/README.md) · [Release notes](CHANGELOG.md)

For the workshop's `PUT /weaving/tally`, the contract requires an integer. The caller supplied a losslessly convertible decimal string. The broker preserves the operation, conditional header and query parameters.

| Original body · HTTP 422 | Corrected body · HTTP 201 |
|---|---|
| `{"picks":"14"}` | `{"picks":14}` |

![Synthetic broker trace showing the rejected string and accepted integer](docs/screenshots/05_type.png)

*Recorded local execution. The workshop returned HTTP 422, accepted the corrected PUT with HTTP 201 and recorded a single effect. The dashboard and traces show synthetic traffic.*

## Follow a decision

1. **Identify the failure.** FastAPI authenticates the caller, resolves the registered operation and records the initial HTTP or transport outcome.
2. **Generate a candidate.** Supported transformations include typed JSON fields, declared aliases, nested envelopes, arrays, enum mappings and explicit units. A retry may be appropriate for a transient failure.
3. **Check permission and evidence.** A proposal must pass scope, schema, safety and policy checks. Replay risk, quotas and the remaining deadline can prevent execution. [Competing values](docs/screenshots/08_ambiguous.png) can lead to abstention.
4. **Verify the effect.** An eligible command gets at most one additional dispatch. Only verified success strengthens positive recovery memory. Remote services still need destination-specific idempotency and reconciliation.

![System architecture showing the broker and recovery decision path](docs/architecture/01_system.png)

| Layer | Implementation |
|---|---|
| API and execution | [FastAPI routes](backend/app/api/v1/), Pydantic, HTTPX, [resilience controls](backend/app/broker/resilience.py) |
| Decisions | [Recovery orchestrator](backend/app/recovery/orchestrator.py), deterministic templates, confidence and policy gates, optional provider adapters |
| Persistence | PostgreSQL, SQLAlchemy, Alembic, [scoped memory](backend/app/memory/), pgvector |
| Graph research | NetworkX, Node2Vec and [isolated strategy experiments](backend/app/evaluation/accelerated/) |
| Operator console | Next.js, React, TypeScript and Cytoscape |

[Dashboard](docs/screenshots/01_overview.png) · [Decision timeline](docs/screenshots/04_decision.png) · [Graph evidence](docs/screenshots/27_network.png) · [Recovery memory](docs/screenshots/14_memory.png)

## Graph-assisted recovery

![Graph evidence in the operator console for synthetic workshop traffic](docs/screenshots/27_network.png)

The console above shows the local demonstration. The separate [research graph](docs/PHASE_16B_1_REPORT.md) had **106,476 nodes and 110,480 relationships**. Node2Vec uses biased random walks to learn 128-dimensional vectors. Nearby vectors can surface related failure patterns. A similarity score alone cannot authorize an edit. Evidence must fit the operation, scope and schema, with policy and safety checks before dispatch.

The operator console includes exact memory and graph inspection. The B0–B5 comparison below runs in a separate research harness. This distribution excludes the private graph and trained vectors.

## Research results

The [accelerated development study](docs/SCAB_ACCELERATED_COMPLETION_REPORT.md) compared six strategies on 500 synthetic scenarios across 20 API families. Each strategy saw the same 300 repair cases, 40 retry cases and 160 negative cases, for 3,000 broker executions.

| Strategy | Verified recoveries / 340 recoverable | Verified / attempted corrections |
|---|---:|---:|
| B0 · Deterministic | 260 (76.47%) | 260/280 |
| B1 · Exact memory | 20 | 20/20 |
| B2 · Structural retrieval | 40 | 40/40 |
| B3 · Node2Vec retrieval | 40 | 40/40 |
| B4 · Hybrid retrieval | 40 | 40/40 |
| B5 · Experimental fusion | **300 (88.24%)** | **300/320 (93.75%)** |

B5 added **40 verified recoveries** over B0. It gained 20 recoveries through verified exact memory and 20 through authorized cross-operation transfer. It abstained correctly on 160/160 negative cases. Retrieval-only strategies had narrower eligibility. The experiment cannot isolate a causal benefit from Node2Vec. B5 remains experimental.

Precision counts verified recoveries per second dispatch, including retries. B5 repaired 260/300 commands and recovered 40/40 transient cases. Each strategy saw the same mock services and eligibility rules for outcomes.

**Generalization is unresolved.** B0 and B5 each recovered 252/252 in fresh synthetic calibration and [39/180 (21.67%)](docs/PHASE_16C_3_REPORT.md) in earlier independent synthetic validation. All 39 were retries. Those inventories differ. The [final eligibility audit](docs/PHASE_16D_FINAL_REPORT.md) screened 1,998 source units and found zero independently verifiable broker trials. Blind performance is unavailable. No real-world accuracy or production guarantee is claimed.

## Run the workshop

Use a clean checkout on a trusted machine. The tested backend environment uses Ubuntu 24.04 or WSL, Python 3.12 with venv, PostgreSQL 16 command-line tools and the matching pgvector extension. Use an unprivileged account and Node.js 22 with npm. The frontend can run in Windows while the backend runs in WSL with loopback forwarding. The two shells need the same checkout. Keep ports 39811 and 39812 free.

```bash
git clone https://github.com/AtharvK-creator/Self-Correcting-Api-Broker.git
cd Self-Correcting-Api-Broker
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.production.txt
python -m pip check
export PATH=/usr/lib/postgresql/16/bin:$PATH
cd backend
bash ../demo/run.sh
```

Wait for **Ready**. The launcher provisions a new temporary PostgreSQL cluster, imports a synthetic OpenAPI contract and seeds 22 commands. It generates credentials, disables model providers and simulates the upstream. No .env, raw dataset, existing database or paid API is needed.

In a second terminal from the repository root run

```bash
npm ci --prefix frontend --no-audit --no-fund
node demo/web.cjs
```

Open [the dashboard](http://127.0.0.1:39812/dashboard). Sign in as `operator` using the temporary password in the first printed workshop directory's `login` file. Keep it private. The [API readiness endpoint](http://127.0.0.1:39811/health/ready) checks the disposable database.

Try the [five-minute walkthrough](demo/README.md). The console uses a separate build under out/. Demo traces are synthetic recordings. To stop, interrupt the frontend with Ctrl+C and create an empty `STOP` file inside the first printed workshop directory. Wait for the temporary database to stop. Never serve this demonstration publicly.

## Tests and reproduction

From the root in a separate Linux shell, activate the Python environment and use the same PostgreSQL PATH. The check script creates its own temporary cluster and runs deployment checks, migrations, backend tests and sustained load.

```bash
source .venv/bin/activate
export PATH=/usr/lib/postgresql/16/bin:$PATH
bash demo/check.sh
npm run type-check --prefix frontend
npm run build --prefix frontend
```

The optional archive-backed test skips when /fixtures/archive.zip is absent. The repository includes aggregate measurements, tests and research code. Reproducing every historical experiment requires original data rights and private frozen indexes. Historical reports describe their own checkpoints. See [dependency notes](docs/DEPENDENCIES.md) and [research limits](docs/phase16d/known_limitations.md).

For a separate development configuration, review [.env.example](.env.example), use fresh secrets and independent databases, and keep external models disabled unless deliberately configured. See [security](SECURITY.md), [operations](docs/PRODUCTION.md) and [contributing](CONTRIBUTING.md). The established SCAP identifiers remain in configuration and data formats.

## Limitations and research directions

A syntactically valid repair can still violate business intent. SCAB cannot infer missing business facts or guarantee exactly-once effects on arbitrary remote systems. Production readiness remains unproven. Useful future experiments include testing on unseen contract families, comparing learned retrieval with exact memory under identical eligibility rules and measuring confidence calibration on independently reviewed outcomes.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Include a synthetic reproduction, expected behavior and regression tests. Keep private traces and credentials out of issues and pull requests.

## License and author

Copyright (c) 2026 [Atharv Kulkarni](https://github.com/AtharvK-creator). Original SCAB software is available under the [MIT License](LICENSE). Preserve the copyright and permission notice when redistributing it. Third-party components remain subject to their respective [licenses](docs/DEPENDENCIES.md).
