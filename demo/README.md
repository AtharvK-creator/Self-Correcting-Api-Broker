# Run a synthetic workshop

The default showcase uses the real FastAPI routes, authentication, OpenAPI importer, orchestrator, SQL store and console. A process-local replacement for both upstream dispatch points invokes Service.send from the accelerated study. Only the workshop routes are understood. The simulator partitions state by correlation. This demonstrates a local receipt check, not provider-side exactly-once delivery.

## Start from a clean SCAB 2.0.0 checkout

Use an unprivileged Linux or WSL shell, PostgreSQL 16 with pgvector installed, PostgreSQL binaries on PATH, Python 3.12 with the backend dependencies and Node 20+ with the frontend packages. Use a fresh shell with no provider variables or production secrets. No Docker, model credentials or existing database required. Keep out/ private and on a machine you control. Under WSL use a private Windows account and restrict the parent folder ACLs.

Terminal one, from the repository root with the Python environment activated

```bash
export PATH=/usr/lib/postgresql/16/bin:$PATH
cd backend
bash ../demo/run.sh
```

Wait for Ready. Keep the first printed workshop directory. The second path is a disposable database and log directory. A fresh random password is saved in the first directory's login file. View it privately, never during a screen share.

Terminal two, from the repository root with frontend/node_modules installed locally

```bash
node demo/web.cjs
```

This builds a separate Next app in out/ using the shipped synthetic recordings. To display your new run's timings, append its first printed directory as a quoted argument, in the filesystem syntax of your Node shell. Supply only your own synthetic workshop output. These records are copied to a publicly readable static asset on the loopback server. Open http://127.0.0.1:39812/dashboard and sign in as operator. The API binds to 127.0.0.1:39811. Keep these ports private.

## Interview sequence

1. Overview shows deliberately failure-heavy traffic. Open Demo traces and select 01. Compare the quoted and numeric picks field. The first replay also rejected a duplicate correlation with 409 and no additional service call.
2. Select 02 for work-zone → work_zone, 03 for a Boolean, 04–05 for array structure, 06 for a nested envelope, 07 for an enum, 08 for scale and unit, 09 for singleton wrapping, 10 for a legacy alias and 11 for a dependency. Use workshop.json for the precise declarations.
3. Select 12 for competing values, 13 for a forbidden call, 14 for an out-of-range value and 15 for an unsuccessful replay. Inspect 16 for a timeout, 17 for 429 with Retry-After and 18 for an unsettled 202. Show Reconciliation. Leave uncertain state unresolved.
4. Compare 01 with 22. Two earlier verified successes support the later edit. The case link alone can be assigned after execution. This example also has a deterministic solution. Use research.json to isolate incremental contributions.
5. For a live command choose Broker → Workshop Dispatch → PUT → /weaving/tally. Set body `{"picks":"14"}`, headers `{"If-Match":"edition-1"}` and query `{"work_zone":"bay-1"}`. Execute once. Inspect View recovery and Graph evidence. The dashboard count increases. Demo traces remain recordings.

traces.json contains the measured broker time in ms, call list, classification, proposals, policy pass, selected flag, prior wins, ledger count and receipt check. A missing second request is intentional. These are sanitized synthetic inputs. Upstream latency fields in this simulator can be zero. The ms field includes broker work and any wait.

## Separate graph experiment

research.json pairs B0 and B5 calls for record (exact) and amend (authorized transfer). trace is extracted from the 24-job development demo pinned in docs/phase16d/isolation.json. simulator_replay contains responses from replaying those exact wires against a new matching Service instance. Both B0 calls stop at 422. B5 sends picks instead of strokes and receives 201. Check transfer, reused, support, candidate, win, ms and calls. The research worker injects a verified recipe as a deterministic candidate, so provider provenance alone cannot identify transfer. This path is experimental and separate from the interactive application.

To repeat the full research demo from backend on Linux with GNU time and the original local out/phase16b1 research index, run `bash scripts/accelerated.sh demo`. The index is excluded from the public package. The regular workshop works without it.

## Stop

Stop the frontend with Ctrl+C. In the first printed workshop folder create an empty file named STOP, for example `touch STOP` from inside that folder. Wait for server stopped. The trap stops only the new cluster. Temporary files remain local for inspection. Keep disposable logs and passwords private. Never commit out/ or use this launcher with production data.
