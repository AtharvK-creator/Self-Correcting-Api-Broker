"""Phase 4 acceptance benchmark. Run only in a disposable scap_phase4_test DB."""
import argparse
import asyncio
import json
import logging
import math
import os
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import httpx
from sqlalchemy import select, text

from app.auth.jwt import create_access_token
from app.auth.scope import _apply_scope
from app.database import _get_engine, _get_session_factory
from app.failures.patterns import upsert_pattern
from app.graph.service import GraphService
from app.graph.traversal import traversal_sql
from app.main import app
from app.models.application import Application, Environment
from app.models.registry import Api
from app.models.users import User


def archive_pairs(path):
    counts = Counter()
    with zipfile.ZipFile(path) as z:
        for name in ("supervised_call_graphs.json", "remaining_call_graphs.json"):
            for row in json.loads(z.read(name)):
                counts.update((e["fromId"], e["toId"]) for e in row["call_graph"])
    degree = Counter(a for a, b in counts)
    keys = sorted({x for pair in counts for x in pair}, key=lambda x: (-degree[x], x))
    index = {k:i for i,k in enumerate(keys)}
    print("Archive observations", sum(counts.values()), "max outdegree", degree[keys[0]])
    return len(keys), [(index[a], index[b]) for a,b in counts]


async def seed_events(db, scope):
    api = Api(**scope, name="orders", registered_host="example.org", base_url="https://example.org")
    db.add(api)
    await db.flush()
    pattern = await db.run_sync(upsert_pattern, scope, fingerprint="bench", api_id=api.id,
        endpoint_id=None, method="GET", path="/orders", failure_class="RATE_LIMIT",
        status=429, seen=datetime.now(timezone.utc))
    await db.execute(text("""
        WITH req AS (
            INSERT INTO request_events(application_id, environment_id, correlation_id, api_id, method, url)
            SELECT :application_id, :environment_id, uuid_generate_v4(), :api, 'GET', '/orders'
            FROM generate_series(1,100000) RETURNING id, correlation_id)
        INSERT INTO failure_events(application_id, environment_id, request_event_id, correlation_id,
            failure_pattern_id, failure_class, failure_signature, http_status)
        SELECT :application_id, :environment_id, id, correlation_id, :pattern, 'RATE_LIMIT','bench',429
        FROM req
    """), dict(**scope, api=api.id, pattern=pattern.id))
    pattern.occurrence_count = 100000
    await db.execute(text("UPDATE graph_edges SET evidence_count=100000 WHERE target_node_id=:p"),
                     {"p":pattern.graph_node_id})


async def seed(factory, name, count, pairs):
    async with factory.begin() as db:
        app_row = Application(name=name, slug="bench-"+name)
        env = Environment(application=app_row, name="test")
        db.add(env)
        await db.flush()
        scope = dict(application_id=app_row.id, environment_id=env.id)
        user = User(username=name, email=name+"@example.org", role="VIEWER", hashed_password="unused",
                    default_application_id=app_row.id, default_environment_id=env.id)
        db.add(user)
        # Distinct UUID range per topology, stable node ordering in every run.
        base = int.from_bytes(name.encode(), "big") << 32
        ids = [uuid.UUID(int=base+i+1) for i in range(count)]
        await db.execute(text("""
            INSERT INTO graph_nodes (id,application_id,environment_id,node_type,external_id,label)
            SELECT id, :application_id, :environment_id,'API',cast(id as text),'fixture'
            FROM unnest(CAST(:ids AS uuid[])) AS id
        """), dict(**scope, ids=ids))
        await db.execute(text("ANALYZE graph_nodes"))
        await db.execute(text("""
            INSERT INTO graph_edges (application_id,environment_id,source_node_id,target_node_id,edge_type)
            SELECT :application_id,:environment_id,a,b,'DEPENDS_ON'
            FROM unnest(CAST(:sources AS uuid[]),CAST(:targets AS uuid[])) AS e(a,b)
        """), dict(**scope, sources=[ids[a] for a,b in pairs], targets=[ids[b] for a,b in pairs]))
        if name == "large":
            await seed_events(db, scope)
        await db.flush()
        return scope, ids[0], user.id


def summary(samples):
    ordered = sorted(samples)
    return [round(ordered[math.ceil(len(samples)*q)-1], 3) for q in (.5,.95)]


def rss_kib():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])


def walk(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from walk(child)


async def measure(factory, name, scope, root, uid, samples):
    depth = 4 if name == "diamond" else 3
    report = {"name":name}
    async with factory() as db:
        db.info["scope"] = scope
        await db.run_sync(lambda s: _apply_scope(s, s.get_transaction() or s.begin(), s.connection()))
        assert await db.scalar(text("SELECT row_security_active('graph_nodes')"))
        svc = GraphService(db, scope)
        query = traversal_sql(depth, False)
        params = dict(**scope, root=root, width=25, cap=100, edge_probe=501)
        async def retrieve():
            return await svc.neighborhood(root, max_depth=depth, max_nodes=100)
        result = await retrieve()
        assert len(result["nodes"]) <= 1+depth*25 and len(result["edges"]) <= 500
        report.update(levels=result["level_sizes"], edges=len(result["edges"]),
                      overflow=result["frontier_overflow_count"])
        sql, fetch, build, service = [], [], [], []
        for _ in range(10):
            plan = (await db.scalar(text("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) "+
                                         query.text), params))[0]
            sql.append(plan["Execution Time"])
        nodes = list(walk(plan["Plan"]))
        if os.getenv("SHOW_PLAN") == name:
            for p in nodes:
                print(p["Node Type"],p.get("Relation Name",""),p.get("Index Name",""),
                      p.get("CTE Name",""),p["Actual Rows"],p["Actual Loops"],
                      p.get("Rows Removed by Join Filter",""),p.get("Filter","")[:160])
        levels = [p["Actual Rows"]*p["Actual Loops"] for p in nodes
                  if p.get("Subplan Name","").startswith("CTE f")]
        assert sum(levels) == len(result["nodes"]) and max(levels) <= 25, levels
        if name == "fanout":
            assert result["frontier_overflow_count"] == 975 and sum(levels) == 26
        report.update(materialized=levels, edge_scan_rows=sum((p["Actual Rows"]+
            p.get("Rows Removed by Filter",0))*p["Actual Loops"] for p in nodes
            if p.get("Relation Name")=="graph_edges"), shared_hits=plan["Plan"]["Shared Hit Blocks"],
            shared_reads=plan["Plan"]["Shared Read Blocks"], temp_writes=plan["Plan"]["Temp Written Blocks"])
        rss = rss_kib()
        for _ in range(samples):
            start = perf_counter()
            result = await retrieve()
            service.append((perf_counter()-start)*1000)
            start = perf_counter()
            (await db.execute(query, params)).all()
            fetch.append((perf_counter()-start)*1000)
            start = perf_counter()
            svc._as_graph(result)
            build.append((perf_counter()-start)*1000)
        report.update(sql_ms=summary(sql), sql_and_fetch_ms=summary(fetch), networkx_ms=summary(build),
                      service_ms=summary(service), rss_delta_kib=rss_kib()-rss)
    token = create_access_token({"sub":str(uid)})
    transport = httpx.ASGITransport(app=app, client=("bench-"+name,123))
    async with httpx.AsyncClient(transport=transport, base_url="http://test",
            headers={"Authorization":"Bearer "+token}) as client:
        path = f"/api/v1/graph/neighborhood/{root}?max_depth=3&max_nodes=100"
        async def request():
            start = perf_counter()
            r = await client.get(path)
            elapsed = (perf_counter()-start)*1000
            assert r.status_code == 200, r.text
            assert r.json()["level_sizes"] == result["level_sizes"][:4]
            return elapsed
        for _ in range(5):
            await request()
        times = [await request() for _ in range(samples)]
        report.update(asgi_ms=summary(times), requests_per_sec=round(1000*samples/sum(times),1))
        if name == "large":
            async def update():
                for _ in range(5):
                    async with factory.begin() as writer:
                        await writer.execute(text("""UPDATE graph_edges SET evidence_count=evidence_count+1
                            WHERE source_node_id=:root AND application_id=:application_id
                            AND environment_id=:environment_id"""), dict(**scope, root=root))
            async def reader():
                return [await request() for _ in range(5)]
            start = perf_counter()
            _, *runs = await asyncio.gather(update(), *(reader() for _ in range(4)))
            report.update(concurrent_ms=summary(sum(runs, [])),
                          concurrent_requests_per_sec=round(20/(perf_counter()-start),1))
            response = await client.get("/api/v1/graph/overview")
            assert response.json()["clusters"][0]["event_count_24h"] == 100000
    print(json.dumps(report), flush=True)
    return report


async def loopback(root, uid, samples):
    """Include HTTP parsing and socket transport on an ephemeral local port."""
    import socket
    import uvicorn

    with socket.socket() as sock:
        # Match an asyncio-created TCP listener when supplying our own socket.
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning",
                                               lifespan="off"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Could not start loopback server")
                await asyncio.sleep(.01)
            token = create_access_token({"sub":str(uid)})
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False,
                    headers={"Authorization":"Bearer "+token}) as client:
                times = []
                for _ in range(samples+5):
                    start = perf_counter()
                    response = await client.get(f"/api/v1/graph/neighborhood/{root}?max_depth=3&max_nodes=100")
                    times.append((perf_counter()-start)*1000)
                    assert response.status_code == 200 and response.json()["level_sizes"] == [1,25]
                return times[5:]
        finally:
            server.should_exit = True
            await task


async def main(args):
    if os.environ.get("APP_ENV") != "testing" or not os.environ["DATABASE_URL"].endswith("/scap_phase4_test"):
        raise RuntimeError("Only use a disposable scap_phase4_test database")
    logging.getLogger('httpx').setLevel(logging.WARNING)
    factory = _get_session_factory()
    if not args.reuse:
        mesh = [(i,(i+j)%100) for i in range(100) for j in range(1,26)]
        dag = [(i+step*10 if step else 0, i+step*10+10 if step<3 else 40)
               for i in range(10) for step in range(4)]
        large = [(i,(i*5+j)%9996) for i in range(9996) for j in range(1,6)]
        large.extend((0,j) for j in range(6,23))
        for name, n, pairs in [("fanout",1001,[(0,i) for i in range(1,1001)]),
                               ("mesh",100,mesh), ("diamond",41,dag), ("large",9996,large),
                               ("archive",*archive_pairs(args.archive))]:
            print("Seeding", name, n, len(pairs), flush=True)
            await seed(factory, name, n, pairs)
        async with factory.begin() as db:
            for table in ("graph_nodes","graph_edges","request_events","failure_events","users"):
                await db.execute(text("ANALYZE "+table))
    for name in ("fanout","mesh","diamond","large","archive"):
        async with factory() as db:
            user = (await db.scalars(select(User).filter_by(username=name))).one()
            scope = dict(application_id=user.default_application_id, environment_id=user.default_environment_id)
        root = uuid.UUID(int=(int.from_bytes(name.encode(), "big") << 32)+1)
        report = await measure(factory, name, scope, root, user.id, args.samples)
        if name == "fanout":
            passed = report["asgi_ms"][1] < 10
            if args.loopback:
                times = await loopback(root, user.id, args.samples)
                print("Fan-out loopback HTTP P50/P95 (ms)", summary(times), flush=True)
                passed = passed and summary(times)[1] < 10
    await _get_engine().dispose()
    if not passed:
        raise SystemExit("High fan-out request P95 exceeded the 10 ms target")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", default="/fixtures/archive.zip")
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--loopback", action="store_true")
    parser.add_argument("--samples", type=int, choices=range(20,71), default=60)
    # Use the same event loop as Uvicorn's auto mode in the backend image.
    try:
        import uvloop
    except ImportError:
        asyncio.run(main(parser.parse_args()))
    else:
        uvloop.run(main(parser.parse_args()))
