"""Phase 7 scale audit. Use a fresh, isolated scap_phase7_test database."""
import argparse
import asyncio
import json
import logging
import os
from time import perf_counter

import httpx
from sqlalchemy import func, select, text

from app.auth.jwt import create_access_token
from app.database import _get_engine, _get_session_factory
from app.main import app
from app.models.events import FailureEvent
from app.models.graph import GraphEdge, GraphNode
from scripts.benchmark_phase4 import loopback, measure, seed, summary


def fixtures():
    yield "fanout", 1001, [(0, i) for i in range(1, 1001)]
    yield "mesh", 100, [(i, (i+j) % 100) for i in range(100) for j in range(1, 26)]
    yield "diamond", 32, [(0, i) for i in range(1, 11)] + [
        pair for i in range(1, 11) for pair in [(i, i+10), (i+10, i+20), (i+20, 31)]]
    for name, n in [("small", 1000), ("large", 9996), ("scale", 100000)]:
        pairs = [(i, (i*5+j) % n) for i in range(n) for j in range(1, 6)]
        if name == "large":
            # The Phase 4 event fixture adds four nodes and three links.
            pairs.extend((0, j) for j in range(6, 23))
        yield name, n, pairs


async def mixed(factory, scope, root, uid):
    """Four concurrent authenticated dashboard readers and one committing writer."""
    async def writer():
        for _ in range(10):
            async with factory.begin() as db:
                await db.execute(text("""UPDATE graph_edges SET evidence_count=evidence_count+1
                    WHERE application_id=:application_id AND environment_id=:environment_id
                    AND source_node_id=:root"""), dict(**scope, root=root))

    async def reader(index):
        times = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(f"reader{index}", 123)),
                base_url="http://test", headers={"Authorization":"Bearer "+create_access_token({"sub":str(uid)})}) as client:
            for _ in range(10):
                start = perf_counter()
                response = await client.get(f"/api/v1/graph/neighborhood/{root}?max_depth=1&include_evidence=true")
                times.append((perf_counter()-start)*1000)
                assert response.status_code == 200, response.text
                data = response.json()
                assert data["level_sizes"] == [1, 5] and len(data["edges"]) == 5
                assert all("confidence" in e for e in data["edges"])
        return times

    start = perf_counter()
    _, *runs = await asyncio.gather(writer(), *(reader(i) for i in range(4)))
    elapsed = perf_counter()-start
    async with factory() as db:
        counts = list(await db.scalars(select(GraphEdge.evidence_count).filter_by(**scope, source_node_id=root)))
        assert counts == [11]*5
    return dict(mixed_ms=summary(sum(runs, [])), mixed_rps=round(40/elapsed, 1), writes=10)


async def main(samples):
    if not __debug__ or os.getenv("APP_ENV") != "testing" or not os.environ["DATABASE_URL"].endswith("/scap_phase7_test"):
        raise RuntimeError("Requires assertions and a disposable scap_phase7_test database")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    factory = _get_session_factory()
    work = {}
    async with factory() as db:
        assert await db.scalar(text("SELECT current_database()")) == "scap_phase7_test"
        assert not await db.scalar(select(GraphNode.id).limit(1)), "Use a fresh database"
    for name, count, pairs in fixtures():
        work[name] = await seed(factory, name, count, pairs)
        del pairs
    async with factory.begin() as db:
        for table in ("graph_nodes", "graph_edges", "request_events", "failure_events", "users"):
            await db.execute(text("ANALYZE " + table))
    for name, (scope, root, uid) in work.items():
        async with factory() as db:
            sizes = [await db.scalar(select(func.count(model.id)).filter_by(**scope))
                     for model in (GraphNode, GraphEdge, FailureEvent)]
        expected = {"small": [1000, 5000, 0], "large": [10000, 50000, 100000],
                    "scale": [100000, 500000, 0], "mesh": [100, 2500, 0],
                    "diamond": [32, 40, 0], "fanout": [1001, 1000, 0]}
        assert sizes == expected[name], (name, sizes)
        result = await measure(factory, name, scope, root, uid, samples)
        assert result["temp_writes"] == 0
        if name == "diamond":
            assert result["levels"] == [1, 10, 10, 10, 1]
        if name == "fanout":
            tcp = summary(await loopback(root, uid, samples))
            target = max(result["asgi_ms"][1], tcp[1]) < 10
            print(json.dumps(dict(fanout_tcp_ms=tcp, below_10ms=target)), flush=True)
        if name == "scale":
            print(json.dumps(await mixed(factory, scope, root, uid)), flush=True)
    await _get_engine().dispose()
    if not target:
        raise SystemExit("High fan-out P95 missed the 10 ms target")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, choices=range(20, 71), default=60)
    args = parser.parse_args()
    try:
        import uvloop
    except ImportError:
        asyncio.run(main(args.samples))
    else:
        uvloop.run(main(args.samples))

