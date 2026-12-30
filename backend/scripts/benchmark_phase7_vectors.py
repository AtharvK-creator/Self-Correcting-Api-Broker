"""Measure pgvector retrieval and storage after benchmark_phase7 in the same QA database."""
import asyncio
import json
import os
from time import perf_counter

import numpy as np
from sqlalchemy import select, text

from app.auth.scope import _apply_scope
from app.database import _get_engine, _get_session_factory
from app.embeddings.pipeline import EMBEDDING_DIM
from app.embeddings.search import SimilaritySearchService
from app.models.graph import GraphNode
from app.models.users import User
from scripts.benchmark_phase4 import summary


async def storage(db):
    return dict((await db.execute(text("""
        SELECT pg_database_size(current_database()) AS database_bytes,
               pg_total_relation_size('graph_nodes') AS node_bytes,
               pg_total_relation_size('graph_edges') AS edge_bytes,
               pg_total_relation_size('embedding_records') AS vector_bytes
    """))).mappings().one())


async def main():
    if not __debug__ or os.getenv("APP_ENV") != "testing" or not os.environ["DATABASE_URL"].endswith("/scap_phase7_test"):
        raise RuntimeError("Only run after the Phase 7 scale benchmark in a disposable database")
    factory = _get_session_factory()
    async with factory() as db:
        assert await db.scalar(text("SELECT current_database()")) == "scap_phase7_test"
        assert not await db.scalar(text("SELECT 1 FROM embedding_records LIMIT 1"))
        user = (await db.scalars(select(User).filter_by(username="scale"))).one()
        scope = dict(application_id=user.default_application_id, environment_id=user.default_environment_id)
        ids = list(await db.scalars(select(GraphNode.id).filter_by(**scope).order_by(GraphNode.id)))
        assert len(ids) == 100000
        print(json.dumps(dict(vectors=0, **await storage(db))), flush=True)

    rng = np.random.default_rng(7)
    samples = rng.standard_normal((len(ids), EMBEDDING_DIM), dtype=np.float32)
    previous = 0
    for count in (1000, 10000, 100000):
        async with factory.begin() as db:
            for i in range(previous, count, 1000):
                values = ["[" + ",".join(map(str, row)) + "]" for row in samples[i:i+1000]]
                await db.execute(text("""
                    INSERT INTO embedding_records (application_id, graph_node_id, model_name,
                        model_version, dimension, embedding, source_revision, space_id)
                    SELECT :application_id, node, 'node2vec', 'v1.0', :dim, CAST(val AS vector), n.embedding_revision, '00000000-0000-0000-0000-000000000000'
                    FROM unnest(CAST(:ids AS uuid[]), CAST(:values AS text[])) AS pairs(node, val) JOIN graph_nodes n ON n.id=node
                """), dict(application_id=scope["application_id"], dim=EMBEDDING_DIM,
                           ids=ids[i:i+1000], values=values))
            await db.execute(text("ANALYZE embedding_records"))
        previous = count
        async with factory() as db:
            sizes = await storage(db)
            db.info["scope"] = scope
            await db.run_sync(lambda s: _apply_scope(s, s.get_transaction(), s.connection()))
            assert await db.scalar(text("SELECT row_security_active('embedding_records')"))
            assert await db.scalar(text("SELECT count(*) FROM embedding_records")) == count
            service = SimilaritySearchService(db, scope)
            times = []
            for idx in rng.integers(count, size=65):
                query = samples[idx].tolist()
                start = perf_counter()
                found = await service.search_by_vector(query, limit=10)
                times.append((perf_counter()-start)*1000)
                assert found and found[0].node_id == ids[idx] and found[0].cosine_similarity > .999
            print(json.dumps(dict(vectors=count, search_ms=summary(times[5:]), **sizes)), flush=True)
    await _get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())

