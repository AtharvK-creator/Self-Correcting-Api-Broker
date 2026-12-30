"""Phase 4 runs only in the disposable PostgreSQL test stack."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.failures.patterns import link_case, record
from app.graph.service import GraphService
from app.graph.traversal import portable_slice
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import RecoveryCase
from app.models.registry import Api, ApiEndpoint
from tests_integration.test_patterns import pytestmark, sample, sessions
from tests_integration.test_phase3 import account, client, headers, scopes


async def make_graph(db, scope, count, pairs):
    base = uuid.uuid4().int & ~0xffff
    ids = [uuid.UUID(int=base+i) for i in range(count)]
    db.add_all([GraphNode(**scope, id=k, external_id=str(k), node_type="API",
                          label="test", attributes={"secret":"hidden"}) for k in ids])
    await db.flush()
    db.add_all([GraphEdge(**scope, source_node_id=ids[i], target_node_id=ids[j],
                          edge_type="DEPENDS_ON") for i,j in pairs])
    await db.flush()
    return ids


async def test_paged_fanout_and_isolation(client, sessions, scopes):
    own, staging, other = scopes
    users = [account(s, "VIEWER") for s in scopes]
    async with sessions.begin() as db:
        db.add_all(users)
        ids = await make_graph(db, own, 1002, [(0,i) for i in range(1,1001)] + [(1,1001)])
    path = f"graph/neighborhood/{ids[0]}"
    assert (await client.get(path)).status_code == 401
    for user in users[1:]:
        assert (await client.get(path, headers=headers(user))).status_code == 404
    client.headers.update(headers(users[0]))
    assert (await client.get(path, params=other)).status_code == 404
    assert (await client.get("graph/overview", params=staging)).status_code == 404
    for key, values in {"max_nodes":[9,101], "max_depth":[0,4],
                        "max_frontier":[4,51], "max_edges":[0,501]}.items():
        for v in values:
            assert (await client.get(path, params={key:v})).status_code == 422
    result = (await client.get(path, params=dict(**own, max_depth=3, max_nodes=100))).json()
    assert result["level_sizes"] == [1,25,1]
    assert result["frontier_overflow_count"] == 975
    assert result["is_truncated"] and result["truncated_at_depth"] == 1
    assert result["execution_time_ms"] >= 0
    assert "hidden" not in str(result)
    page = (await client.get(path, params=dict(max_depth=1, after=result["next_after"]))).json()
    assert [n["id"] for n in page["nodes"][1:]] == list(map(str, ids[26:51]))
    assert len(page["edges"]) == 25
    end = (await client.get(path, params=dict(max_depth=1, after=str(ids[1000])))).json()
    assert end["level_sizes"] == [1] and not end["is_truncated"]
    capped = (await client.get(path, params=dict(max_nodes=10, max_frontier=25))).json()
    assert capped["level_sizes"] == [1,9]
    assert capped["truncation_reasons"] == ["node_limit"]
    assert (await client.get(path, params=dict(after=str(ids[1])))).status_code == 422
    detail = (await client.get(f"graph/nodes/{ids[0]}")).json()
    assert len(detail["outgoing_edges"]) == 500 and detail["is_truncated"]


async def test_clusters_and_case_evidence(client, sessions, scopes):
    user = account(scopes[0], "VIEWER")
    async with sessions.begin() as db:
        db.add(user)
        for scope in scopes:
            api = Api(**scope, name="orders", registered_host="example.org", base_url="https://example.org")
            db.add(api)
            await db.flush()
            db.add(ApiEndpoint(api_id=api.id, method="GET", path="/orders/{id}"))
            for i in range(2):
                req, failure = sample(api.id)
                event = await db.run_sync(record, req, scope, failure)
                if i == 0:
                    event.created_at = datetime.now(timezone.utc) - timedelta(days=2)
            if scope == scopes[0]:
                p = event.failure_pattern
                case = RecoveryCase(**scope, api_id=api.id, failure_pattern_id=p.id,
                                    failure_signature="test", context_signature="test",
                                    source="DETERMINISTIC", correction={"secret":"hidden"})
                db.add(case)
                await db.flush()
                await db.run_sync(link_case, p, case)
    client.headers.update(headers(user))
    overview = (await client.get("graph/overview", params=scopes[0])).json()
    assert overview["environment"] == "production"
    assert overview["total_apis"] == overview["total_endpoints"] == overview["total_patterns"] == 1
    assert overview["clusters"] == [dict(failure_class=p.failure_class, pattern_count=1,
                                         event_count_24h=1, primary_apis=["orders"])]
    data = (await client.get(f"graph/neighborhood/{p.graph_node_id}")).json()
    assert not data["is_truncated"] and data["truncated_at_depth"] is None
    assert data["nodes"][0]["attributes"]["occurrence_count"] == 2
    assert data["nodes"][1]["attributes"]["maturity"] == case.maturity
    assert data["edges"][0]["edge_type"] == "RESOLVED_BY"
    assert data["edges"][0]["evidence_count"] == 1
    assert "hidden" not in str(data)


async def test_global_level_budget_diamond_cycles_and_depth(sessions, scopes):
    async with sessions() as db:
        ids = await make_graph(db, scopes[0], 13,
            [(0,1),(0,2),(1,0),(2,2),(1,3),(2,3),(1,9),(2,4),(2,8),(3,10),(10,11),(9,12)])
        svc = GraphService(db, scopes[0])
        for depth, width, cap in [(3,2,15),(2,10,5),(1,2,15),(4,10,15),(0,1,1)]:
            result = await svc.neighborhood(ids[0], max_depth=depth, max_frontier=width, max_nodes=cap)
            assert result == await portable_slice(db, scopes[0], ids[0], depth, width, cap, 500, None)
            assert len(result["nodes"]) <= min(cap, 1 + depth * width)
            assert max(result["level_sizes"]) <= width
            if depth == 3:
                assert [n["id"] for n in result["nodes"]] == [str(ids[i]) for i in [0,1,2,3,4,10]]
                assert result["frontier_overflow_count"] == 2
            if depth == 1:
                assert result["truncated_at_depth"] == 2
            if depth == 4:
                assert not result["is_truncated"]
        assert await db.scalar(text("SHOW statement_timeout")) == "2s"


async def test_dense_mesh_and_edge_cap(sessions, scopes):
    async with sessions() as db:
        ids = await make_graph(db, scopes[0], 100,
                               [(i,(i+j)%100) for i in range(100) for j in range(1,26)])
        svc = GraphService(db, scopes[0])
        result = await svc.neighborhood(ids[0], max_depth=3, max_nodes=100)
        assert result["level_sizes"] == [1,25,25,25]
        assert len(result["edges"]) == 500 and "edge_limit" in result["truncation_reasons"]
        returned = {n["id"] for n in result["nodes"]}
        assert all({e["source"], e["target"]} <= returned for e in result["edges"])
        assert result == await svc.neighborhood(ids[0], max_depth=3, max_nodes=100)
        assert result == await portable_slice(db, scopes[0], ids[0], 3, 25, 100, 500, None)


async def test_graph_timeout_is_recoverable(client, sessions, scopes):
    user = account(scopes[0], "VIEWER")
    async with sessions.begin() as db:
        db.add(user)
        ids = await make_graph(db, scopes[0], 2, [(0,1)])
    client.headers.update(headers(user))
    path = f"graph/neighborhood/{ids[0]}"
    async with sessions() as locker:
        await locker.execute(text("LOCK TABLE graph_edges IN ACCESS EXCLUSIVE MODE"))
        response = await client.get(path)
        assert response.status_code == 504 and response.json() == {"detail":"Graph query timed out"}
    assert (await client.get(path)).status_code == 200


async def test_request_guards_and_response_headers(monkeypatch, client, sessions, scopes):
    from app.auth.middleware import RateLimiter
    monkeypatch.setattr("app.auth.middleware._rate_limiter", RateLimiter(max_requests=2))
    user = account(scopes[0], "VIEWER")
    async with sessions.begin() as db:
        db.add(user)
    token = headers(user)["Authorization"]
    response = await client.get("graph/overview", headers=[("Authorization",token), ("Authorization",token)])
    assert response.status_code == 401 and "x-correlation-id" in response.headers
    client.headers.update(headers(user))
    response = await client.get("graph/overview", headers={"X-Correlation-ID":"scope-check"})
    assert response.status_code == 200 and response.json()["clusters"] == []
    assert response.headers["X-Correlation-ID"] == "scope-check"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["X-RateLimit-Remaining"] == "0"
    response = await client.get("graph/overview")
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
