# Phase 10 — embedding freshness and recovery knowledge

## Scope and rollout

The Phase 9 checkpoint is `39f021c`. The existing code had scoped graph traversal, 128-dimensional Node2Vec storage, cosine search, exact fingerprint reuse, and success-based maturity. Incremental training followed one hop and included edges outside the selected set. Search lacked training-space and age checks. The broker consulted neighbors only for provider context.

The [migration](../backend/alembic/versions/0007_embedding_freshness.py) adds structural revisions, generation timestamps, training-space IDs and a row-security-aware status view. Existing vectors remain in place and start stale. The database at revision 0006 remains usable with deterministic retrieval while deployment is pending. No migration or embedding training was run against the existing application database. Development Compose still upgrades to head on backend startup. For a managed deployment, back up and verify the database, apply `alembic upgrade head` as the migration owner, then enable the selected worker scopes.

## Maintenance

Use a trusted maintenance account with access to the selected application and environment. The HTTP role remains read-only for embeddings. Run from the backend container with the relevant UUIDs.

```sh
python -m scripts.refresh_embeddings status --application APP_UUID --environment ENV_UUID
python -m scripts.refresh_embeddings incremental --application APP_UUID --environment ENV_UUID --batch 32
python -m scripts.refresh_embeddings full --application APP_UUID --environment ENV_UUID
```

For scheduled runs, configure the database URLs, signing secret and environment settings, plus `SCAP_EMBEDDING_APP_ID` and `SCAP_EMBEDDING_ENV_ID`. The opt-in Compose service starts with `docker compose --profile embeddings up -d --build embedding-worker`. It checks every 15 minutes and attempts consolidation during the 02:00 UTC hour. Each worker targets one explicit scope. An advisory lock prevents overlapping training in the same environment.

- New nodes, missing vectors, incompatible metadata, changed edge endpoints and vectors older than 24 hours are stale. Evidence counts alone do not change the training graph. Changes to edge weights, topology or verification invalidate their endpoints. The next local run includes neighboring nodes up to two hops away.
- Training uses observed or verified edges, bounded batches and structural inputs. Isolated nodes stay stale. Each run gets a distinct space ID, so partial refresh can temporarily reduce recall across batches. Full consolidation restores a shared space. No random substitute is generated for isolated nodes.
- Incremental work is capped at 64 seeds, 512 nodes and 4,096 induced edges. Full consolidation stops beyond 10,000 nodes or 50,000 edges. Both paths limit squared degree to 2,000,000. Larger production graphs need a separately sized training plan. The earlier 100,000-vector benchmark tested search, not training capacity.
- Search excludes stale rows, other generations, merged patterns and ineligible memory. Optional vector queries use a savepoint and a 500 ms database timeout in the broker. Exact matching and structural rules remain independent of vectors. A related established case must match the active endpoint, API, version, class and status. Its suggestion requires review and contributes no success counts to the current pattern.

## Knowledge lifecycle

Version IDs bind new recovery cases to the imported contract. Historical cases without a version cannot supply exact evidence for an imported version. Verified outcomes update confidence and maturity. Establishment requires five successes and at most 20% failures out of all outcomes. An established case above 20% failures returns to validated. At least three failures and a failure share of 50% or higher retire a case. These are conservative operating defaults to calibrate against representative traffic. Transitions are audited.

Administrators can retire a case via `POST /api/v1/recovery-memory/{case_id}/deprecate`. Retired cases remain visible in the memory filter. Equivalent edits on the same pattern and contract are blocked, including suggestions regenerated from templates or a provider.

## Environment promotion

Use the [maintenance command](../backend/scripts/promote_memory.py) only from an access-controlled operator console. The actor parameter identifies the responsible administrator. The privileged database connection establishes operator trust. The script checks the active administrator's grants for both environments within the same application.

```sh
python -m scripts.promote_memory --actor ADMIN_UUID --case SOURCE_CASE_UUID --pattern PRODUCTION_PATTERN_UUID
```

An independent production reviewer inspects and approves the resulting promotion request in the broker queue. Repeat the command with `--approval APPROVAL_UUID` before expiry. The script checks the current source and target, imported schema projections and definitions, current policy, reviewed proposal and existing target memory again. It creates a validated target case with zero local wins and neutral confidence. No upstream request is sent. Both scopes receive audit entries. Only active development or staging knowledge with established maturity and a matching production pattern qualifies. Schema comparison covers SCAP's imported subset, not every OpenAPI feature.

## Verification

The final clean run passed all 250 backend tests in 137.85 seconds, including the 10,000-observation workload and graph archive. Database integrity validation passed. One Starlette TestClient deprecation warning remains. A separate downgrade and upgrade on disposable data preserved all 60 vector values, IDs, node references and creation timestamps, and marked the legacy rows stale. The existing database retained one application, four environments, 16 policies and 26 evaluations. Its readiness check passed.

The [Phase 10 integration tests](../backend/tests_integration/test_phase10.py) exercise real Node2Vec training, scope isolation, two-hop boundaries, generation isolation, concurrent revision changes, stale fallback, consolidation, independent review, promotion, negative outcomes and retirement. The maintenance command refreshed 45 stale fixture nodes into one active space. The initial synthetic adjacent pattern failed the separate integrity check. The replacement test generates the second pattern through the broker, including its failure event and graph links. The validator now also checks embedding status coverage and fresh vector metadata.

The frontend production build and Compose profile validation passed. No live model calls, production traffic, or unattended overnight scheduling were used.
