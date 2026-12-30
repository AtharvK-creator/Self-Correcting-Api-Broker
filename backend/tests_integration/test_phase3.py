"""Real PostgreSQL/pgvector and ASGI tests. No external requests."""
import json
import uuid
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.auth.jwt import create_access_token
from app.auth.scope import _apply_scope
from app.broker.upstream import UpstreamResponse
from app.database import get_db
from app.embeddings.pipeline import EMBEDDING_DIM, EmbeddingPipeline
from app.embeddings.search import SimilaritySearchService
from app.failures.patterns import record
from app.graph.service import GraphService
from app.main import app
from app.models.application import Application, Environment
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import ApprovalRequest, AuditEvent, CorrectionCandidate, EvaluationRun, Policy, RecoveryAttempt
from app.models.registry import Api
from app.models.users import User
from tests_integration.test_patterns import pytestmark, sample, sessions


@pytest_asyncio.fixture
async def scopes(sessions):
    async with sessions.begin() as db:
        a, b = [Application(name=uuid.uuid4().hex, slug=uuid.uuid4().hex) for _ in range(2)]
        envs = [Environment(application=owner, name=name)
                for owner, name in [(a, "production"), (a, "staging"), (b, "production")]]
        db.add_all(envs)
        await db.flush()
        return [dict(application_id=e.application_id, environment_id=e.id) for e in envs]


def account(scope, role="ADMIN"):
    return User(id=uuid.uuid4(), username=uuid.uuid4().hex, email=uuid.uuid4().hex+"@example.org",
                hashed_password="unused", role=role, default_application_id=scope.get("application_id"),
                default_environment_id=scope.get("environment_id"))


def headers(user):
    # Deliberately overclaim privileges. Authorization must use the DB account.
    return {"Authorization": "Bearer "+create_access_token({"sub": str(user.id), "role": "ADMIN"})}


def choose(scope):
    return {"X-Application-ID": str(scope["application_id"]), "X-Environment-ID": str(scope["environment_id"])}


@pytest_asyncio.fixture
async def client(sessions):
    async def database():
        async with sessions() as db:
            yield db
            await db.commit()
    app.dependency_overrides[get_db] = database
    try:
        transport = httpx.ASGITransport(app=app, client=(uuid.uuid4().hex, 123))
        async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1/") as c:
            yield c
    finally:
        del app.dependency_overrides[get_db]


async def test_access_and_grant_revocation(client, sessions, scopes):
    a, staging, b = scopes
    viewer, dev, unknown, admin = account(a, "READ_ONLY"), account(a, "DEVELOPER"), account({}), account(a)
    async with sessions.begin() as db:
        db.add_all([viewer, dev, unknown, admin])
        await db.flush()
        from scripts.manage_scope import manage
        slug = (await db.get(Application, a["application_id"])).slug
        assert await manage(db, "grant", admin.id, slug, "staging")
        assert not await manage(db, "grant", admin.id, slug, "staging")
    for token in ["", "Bearer wrong", "Bearer "+create_access_token({"sub":"invalid"})]:
        assert (await client.get("apis", headers={"Authorization":token})).status_code == 401
    assert (await client.get("apis", headers=headers(unknown))).status_code == 403
    assert (await client.post("apis", headers=headers(viewer), json={})).status_code == 403
    assert (await client.post("policies", headers=headers(dev), json={})).status_code == 403
    assert (await client.post(f"approvals/{uuid.uuid4()}/approve", headers=headers(dev), json={})).status_code == 403
    client.headers.update(headers(admin))
    assert [s["environment"] for s in (await client.get("auth/scopes")).json()] == ["production", "staging"]
    run = await client.post("evaluation/runs", json=dict(name="scope", baseline="B0", scenario_set="test"))
    assert run.status_code == 201
    assert (await client.get("evaluation/runs/latest")).json()["id"] == run.json()["id"]
    assert (await client.get("evaluation/runs/latest", headers=choose(staging))).status_code == 404
    assert (await client.get("apis", headers={"X-Application-ID":str(a["application_id"])})).status_code == 400
    assert (await client.get("apis", headers=choose(b))).status_code == 404
    assert (await client.get("apis", headers=choose(staging))).status_code == 200
    async with sessions.begin() as db:
        assert await manage(db, "revoke", admin.id, slug, "staging")
    assert (await client.get("apis", headers=choose(staging))).status_code == 404
    async with sessions.begin() as db:
        (await db.get(User, admin.id)).is_active = False
    assert (await client.get("apis")).status_code == 401


@pytest.mark.parametrize("other", [1, 2])
async def test_http_boundary(client, sessions, scopes, other):
    own, foreign = scopes[0], scopes[other]
    user, reviewer = account(own), account(foreign, "REVIEWER")
    async with sessions.begin() as db:
        api = Api(**foreign, name="shared", registered_host="example.org", base_url="https://example.org")
        run = EvaluationRun(**foreign, name="private", baseline="B0", scenario_set="test")
        db.add_all([user, reviewer, api, run])
        await db.flush()
        req, failure = sample(api.id)
        event = await db.run_sync(record, req, foreign, failure)
        pattern = event.failure_pattern
        attempt = RecoveryAttempt(**foreign, correlation_id=req.correlation_id)
        cand = CorrectionCandidate(**foreign, correlation_id=req.correlation_id, action_type="test", provenance="TEST")
        db.add_all([attempt, cand, AuditEvent(**foreign, correlation_id=req.correlation_id, event_type="TEST")])
        await db.flush()
        approval = ApprovalRequest(**foreign, candidate_id=cand.id, correlation_id=req.correlation_id)
        db.add(approval)
    client.headers.update(headers(user))
    for path in [f"apis/{api.id}", f"requests/{event.request_event_id}", f"recovery/{attempt.id}",
                 f"recovery/{attempt.id}/candidates", f"graph/nodes/{pattern.graph_node_id}",
                 f"evaluation/runs/{run.id}"]:
        assert (await client.get(path)).status_code == 404, path
    for path in ["apis", "approvals", "failure-patterns", "graph/search", "audit", "recovery-memory"]:
        assert (await client.get(path)).json() == [], path
    assert (await client.get("analytics/summary")).json()["total_requests"] == 0
    assert (await client.get(f"audit/correlation/{req.correlation_id}")).json()["event_count"] == 0
    assert (await client.patch(f"apis/{api.id}", json={"is_active":False})).status_code == 404
    for path, body in [(f"evaluation/runs/{run.id}/execute", {}),
                       (f"failure-patterns/{pattern.id}/split", {"header_present":"X-Revision"}),
                       (f"approvals/{approval.id}/approve", {}), ("approvals", {"candidate_id":str(cand.id)}),
                       ("broker/execute", {"api_id": str(api.id), "endpoint_path":"/test"})]:
        assert (await client.post(path, json=body)).status_code == 404, path
    result = await client.post("apis", json=dict(name="shared", registered_host="example.org",
                                                  base_url="https://example.org", **choose(foreign)))
    assert result.status_code == 201
    assert (await client.get("apis")).json() == [result.json()]
    client.headers.update(headers(reviewer))
    assert (await client.get(f"graph/nodes/{pattern.graph_node_id}")).status_code == 200
    assert (await client.get("analytics/summary")).json()["total_requests"] == 1
    result = await client.post(f"approvals/{approval.id}/approve", json={})
    assert result.json()["reviewer_id"] == str(reviewer.id)


async def test_recovery_across_commits(client, sessions, scopes, monkeypatch):
    calls = []
    async def upstream(**kw):
        calls.append(kw["url"])
        corrected = len(calls) == 2
        return UpstreamResponse(status_code=200 if corrected else 400, headers={}, latency_ms=1,
                                body={"saved":True} if corrected else {"error":"unknown field"}, is_success=corrected, correlation_id=kw["correlation_id"])
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    corr = str(uuid.uuid4())
    for scope in scopes:
        user = account(scope, "DEVELOPER")
        async with sessions.begin() as db:
            db.add(user)
            if scope == scopes[0]:
                db.add(Policy(**scope, action_type="parameter_rename", tier="AUTO_ELIGIBLE"))
        client.headers.update(headers(user))
        result = await client.post("apis", json=dict(name="orders", registered_host="example.org",
                                                     base_url="https://example.org"))
        payload = dict(api_id=result.json()["id"], endpoint_path="/orders/1", body={"customerId":123})
        for expected in [200,409]:
            result = await client.post("broker/execute", json=payload, headers={"X-Correlation-ID":corr})
            assert result.status_code == expected, result.text
            if expected == 200:
                assert result.json()["attempt_count"] == (2 if scope == scopes[0] else 1)
                rid = result.json()["recovery_id"]
                assert (await client.get(f"recovery/{rid}")).status_code == 200
        assert (await client.get("analytics/summary")).json()["total_recovery_attempts"] == 1
        cases = (await client.get("recovery-memory")).json()
        if scope == scopes[0]:
            case_id = cases[0]["id"]
        else:
            assert cases == []
            assert (await client.get(f"recovery-memory/{case_id}")).status_code == 404
    assert len(calls) == 4


async def test_rls_denies_raw_reads_and_writes(sessions, scopes):
    async with sessions() as db:
        for scope in scopes:
            db.add(GraphNode(**scope, node_type="API", external_id="same", label="test"))
        await db.flush()
        db.info["scope"] = scopes[0]
        await db.run_sync(lambda s: _apply_scope(s, s.get_transaction(), s.connection()))
        assert await db.scalar(text("select row_security_active('graph_nodes')"))
        assert (await db.scalars(text("select environment_id from graph_nodes"))).all() == [scopes[0]["environment_id"]]
        with pytest.raises(DBAPIError) as err:
            await db.execute(text("""INSERT INTO graph_nodes(application_id,environment_id,node_type,external_id,label)
                                    VALUES(:application_id,:environment_id,'API','foreign','test')"""), scopes[1])
        assert err.value.orig.sqlstate == "42501"
        await db.rollback()
        assert not await db.scalar(text("select row_security_active('graph_nodes')"))


@pytest.mark.parametrize("archive", [False, True])
async def test_identical_graphs_and_embeddings(sessions, scopes, archive):
    edges = [("a","a"), ("a","b"), ("b","a")]
    if archive:
        source = Path("/fixtures/archive.zip")
        if not source.is_file():
            pytest.skip("Optional read-only graph archive not mounted")
        with zipfile.ZipFile(source) as z:
            rows = json.loads(z.read("supervised_call_graphs.json"))
        edges = [(edge["fromId"], edge["toId"]) for row in rows for edge in row["call_graph"]][:80]
    vector = np.ones(EMBEDDING_DIM)
    keys = list(dict.fromkeys(k for pair in edges for k in pair))
    async with sessions() as db:
        copies = []
        for scope in scopes:
            nodes = {k: GraphNode(**scope, node_type="REQUEST_CONTEXT", external_id=k, label="test") for k in keys}
            db.add_all(nodes.values())
            await db.flush()
            db.add_all([GraphEdge(**scope, source_node_id=nodes[a].id, target_node_id=nodes[b].id,
                                  edge_type="SIMILAR_CONTEXT") for a,b in set(edges)])
            await db.flush()
            for k in keys[:2]:
                await EmbeddingPipeline(db, scope)._upsert_embedding(nodes[k].id, vector)
            copies.append([n.id for n in nodes.values()])
        for scope, ids in zip(scopes, copies):
            svc = SimilaritySearchService(db, scope)
            graph = GraphService(db, scope)
            for kind in [None, "REQUEST_CONTEXT"]:
                hits = await svc.search_by_vector(vector.tolist(), node_type=kind, min_similarity=0.999)
                assert {r.node_id for r in hits} == set(ids[:2])
            assert [r.node_id for r in await svc.find_similar_contexts(ids[0])] == [ids[1]]
            for group in copies:
                g = await graph.get_neighborhood(context_node_id=group[0])
                if group is ids:
                    assert g and set(g) <= set(map(str,ids))
                else:
                    assert not g
                    assert await svc.search_by_node_id(group[0]) == []
                    with pytest.raises(ValueError):
                        await EmbeddingPipeline(db, scope)._upsert_embedding(group[0], vector)
