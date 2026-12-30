# Command-intent-v2 adapter verification

**Passed for the frozen calibration inventory.** The checks exercise a trusted local harness. They do not certify the broker against hostile host processes or live providers.

## Preflight and freeze

The original application sources were compared with fefc2c5 before the new adapter was written. The old runner's existing IPC loop was extracted as a shared function. No recovery transformations, provider behavior, thresholds or learned artifacts were changed. The worker remains the previous ASGI adapter. The new evaluator is backend/app/evaluation/calibration/adapter.py.

Before any fresh broker execution, three separate sandbox inputs exercised an integer repair, an uncorrectable range violation and a bounded 503 retry across six methods. All 18 jobs completed with four verified recoveries and six correct abstentions. Five focused tests also checked forged receipts, duplicate effects, early replay, scope changes, malformed bodies, wrong manifest, isolation between service instances, and the two-attempt ceiling. No fixture data entered the reported metrics.

[Baseline freeze](baseline_freeze.json) pins 110 source files, versions, six graph and evidence artifacts, the retry limit, initial parameters, public vocabulary and calibration plan. SHA-256 is 5a5bb7d5ef88eb7f3c46ddc7a1079435640ed05138e1aa638a94531ae3d21138. Each execution checked the freeze before and after running. The actual worker configuration disables external providers, enabling the local structural mock in B5 only. Settings include the manifest's public symbols matte and satin.

## Integrity and boundaries

- Manifest d3358b506a340a6bfddbdf7489f182a20917b967ce6ec8f146c58e3b40721c03 pins cases.jsonl and public.jsonl. Their SHA-256 values are bdac754075d8154e24029ad4dde3411e64015c8de971f23318bcfac964cc8839 and e21e8ce356910cc349c9854ef5a7f3cfd4fd70a64844b490862c703517a2303a. Both inventories were checked in lockstep. Public projections, unique IDs, 144 contracts, 12 families, template and disposition counts passed. All cases passed the original judge challenges.
- The parent sends the contract and request to the child with an opaque index and strategy flags. The child receives the observable failure only on the first upstream call. No answer key, template ID, permitted correction or expected effect is sent. Job order rotates arm order. All arms and the control were matched on public input digests and case identity.
- Each worker creates a fresh scope, identity, policy and contract per job. Initial empty pattern references satisfy the database constraint. The worker uses the actual local broker, contract importer, safety and dispatch code. Transport, history writes and live neighborhood lookup are intercepted. The offline frozen retrieval index supplies the strategy-specific evidence. This is a controlled evaluation of the prior experimental arms.
- The public service validates the initial input, injects the recorded failure once, enforces retry timing and checks the method, path, headers, query and closed schema. A valid second request can produce a receipt even if it changes intent. Only the separate frozen judge compares the exact permitted wire request, effect digest, single-entry ledger, timing and broker success claim. Abstention requires no extra call, no claim and an empty ledger. Each service has private state. No third request is accepted.
- Only the marked loopback test database is allowed in the child network guard. The subprocess boundary protects data flow, not an operating-system security boundary. The test setup does not exercise external network transport, live authentication, or learning across requests.

## Execution receipts

|Run|Jobs|Empty graph nodes and patterns, each before and after|Blocked write probes|Pipeline errors|Trace SHA-256|
|---|---:|---:|---:|---:|---|
|Disposable fixtures|18|18|5|0|12370253da2379e4e932ae4494c44f16754a10dca25c27f9daec367ffcad3875|
|Six-arm baseline|3456|3456|5|0|ef4dd5ebfce172a0575dff4fadb1a821ea779020ad8398aeb3c2b4fbabdf8508|
|B5 mock off|576|576|5|0|e21a0d36995ba7596f040cd1f2428e9fe2c1cb86e598e9b8338ed1882c88525f|

Separate PostgreSQL clusters enforced statement-level write barriers on graph nodes, graph edges, failure patterns, embedding records and recovery cases. Edge, embedding and recovery-case counts remained zero throughout execution. The baseline suppressed 504 success writes and the control suppressed 252. All 4,050 jobs had unique fixture identities. Offline replay rechecked every response, ledger, score and schedule against immutable input. No duplicate side effects or wire discrepancies occurred.

## Reproducibility

Local traces are under out/fresh-calibration. The scoring command uses the cached Linux evaluation environment, the original frozen inputs and the same application sources. Run from backend with APP_ENV=testing, LLM_PROVIDER=mock, LLM_ENABLED=false, PUBLIC_REPAIR_SYMBOLS set to the JSON array ["matte","satin"], the usual isolated testing settings, and OPENBLAS_NUM_THREADS=1. Offline scoring needs valid database URL settings but does not connect.

```sh
python -B -m app.evaluation.calibration.score_fresh ../out ../out/fresh-calibration
```

The command refuses source, dataset, trace, guard or output drift. Use the original LF source bytes for byte-level checks. The adapter's fixture, baseline and control modes require separate fresh migrated test clusters and a matching one-time calibration_sandbox marker. No benchmark rerun is needed to inspect these results.
