"""Scoped vector maintenance, graph retrieval and memory retirement."""
import uuid
from unittest.mock import AsyncMock

import numpy as np
import pytest
from sqlalchemy import select, text

from app.broker.upstream import UpstreamResponse
from app.config import get_settings
from app.embeddings.pipeline import EmbeddingPipeline
from app.embeddings.search import SimilaritySearchService
from app.memory.retrieval import neighbors
from app.memory.service import RecoveryMemoryService
from app.models.events import FailurePattern
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import AuditEvent, Policy, RecoveryCase
from app.models.users import UserScope
from scripts.promote_memory import promote
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase8 import SPEC


async def state(db, node):
    return (await db.execute(text("SELECT * FROM scap_embedding_status WHERE graph_node_id=:node"),
                             dict(node=node))).mappings().one()


async def test_refresh(sessions, scopes):
    scope = scopes[0]
    async with sessions.begin() as db:
        nodes = [GraphNode(**scope, node_type="REQUEST_CONTEXT", external_id=str(i), label="private")
                 for i in range(6)]
        db.add_all(nodes)
        await db.flush()
        ids = [n.id for n in nodes]
        edges = [GraphEdge(**scope, source_node_id=a, target_node_id=b, verification_status="OBSERVED",
                           edge_type="SIMILAR_CONTEXT") for a, b in zip(ids, ids[1:5])]
        db.add_all(edges)
        await db.flush()
        assert (await state(db, ids[0]))["is_stale"]
        pipeline = EmbeddingPipeline(db, scope)
        assert await pipeline.run_incremental([ids[0]]) == 3
        first = await state(db, ids[0])
        assert not first["is_stale"] and first["generated_at"] and first["dimension"] == 128
        assert (await state(db, ids[2]))["space_id"] == first["space_id"]
        assert (await state(db, ids[3]))["is_stale"]
        assert await pipeline.run_incremental([ids[4]]) == 3
        assert (await state(db, ids[2]))["space_id"] != first["space_id"]
        search = SimilaritySearchService(db, scope)
        hits = await search.search_by_node_id(ids[0], min_similarity=-1)
        assert [r.node_id for r in hits] == [ids[1]]
        edges[0].weight = 2
        await db.flush()
        assert (await state(db, ids[0]))["is_stale"]
        assert not await search.search_by_node_id(ids[0], min_similarity=-1)
        assert not await pipeline._upsert_embedding(ids[0], np.ones(128), revision=first["embedding_revision"])
        assert await pipeline.refresh_stale() >= 2
        stats = await pipeline.run_full_pipeline()
        assert stats["embeddings_updated"] == stats["embeddings_stored"] == 5
        assert (await state(db, ids[5]))["is_stale"]
        assert len(await search.search_by_node_id(ids[0], min_similarity=-1)) == 4
        await db.execute(text("UPDATE embedding_records SET generated_at=now()-interval '25 hours' WHERE graph_node_id=:id"),
                         {"id": ids[1]})
        assert len(await search.search_by_node_id(ids[0], min_similarity=-1)) == 3
        with pytest.raises(ValueError):
            await pipeline._upsert_embedding(ids[0], np.zeros(128))
        with pytest.raises(ValueError):
            await search.search_by_vector([float("nan")]*128)
        assert await EmbeddingPipeline(db, scopes[1]).run_incremental([ids[0]]) == 0


async def test_promotion_retrieval_and_retirement(sessions, client, scopes, monkeypatch):
    prod, stage, outside = scopes
    admin, reviewer, outsider = account(prod), account(prod, "REVIEWER"), account(outside)
    async with sessions.begin() as db:
        db.add_all([admin, reviewer, outsider])
        await db.flush()
        db.add(UserScope(user_id=admin.id, **stage))
        for scope in (prod, stage):
            db.add(Policy(**scope, action_type="parameter_rename", tier="AUTO_ELIGIBLE"))
    async def upstream(**kw):
        ok = "account_id" in kw["body"]
        return UpstreamResponse(status_code=200 if ok else 400, headers={}, latency_ms=1, is_success=ok,
            correlation_id=kw["correlation_id"], body={"saved": True} if ok else {"error": "unknown field"})
    monkeypatch.setattr(get_settings(), "llm_enabled", False)
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    from tests_integration.test_phase3 import choose
    for scope in (stage, prod):
        auth = {**headers(admin), **choose(scope)}
        imported = await client.post("integrations/import/openapi", headers=auth, files={"file": ("orders.yaml", SPEC)})
        body = dict(api_id=imported.json()["apis"][0]["api_id"], endpoint_path="/orders/42", method="PUT",
                    body={"accountId": 7}, recovery_mode="auto" if scope == stage else "disabled")
        for _ in range(5 if scope == stage else 1):
            result = await client.post("broker/execute", json=body, headers=auth)
            assert result.json()["status"] == ("recovered" if scope == stage else "failure"), result.text
    async with sessions.begin() as db:
        source = await db.scalar(select(RecoveryCase).filter_by(**stage))
        assert source.maturity == "ESTABLISHED" and source.version_id
        target = await db.scalar(select(FailurePattern).filter_by(**prod))
        assert target.endpoint_id
        args = (admin.id, source.id, target.id)
        approval_id = await promote(db, *args)
    path = "approvals/" + str(approval_id)
    assert (await client.get(path, headers=headers(reviewer))).json()["source"] == "PROMOTION"
    assert (await client.post(path+"/approve", headers=headers(admin), json={})).status_code == 403
    assert (await client.post(path+"/approve", headers=headers(reviewer), json={})).status_code == 200
    async with sessions.begin() as db:
        await promote(db, *args, approval_id)
    second = await client.post("broker/execute", headers=headers(admin),
                               json={**body, "body": {"accountId": 7, "profile": {}}})
    assert second.json()["status"] == "failure"
    async with sessions.begin() as db:
        with pytest.raises(ValueError):
            await promote(db, *args, approval_id)
        new = await db.scalar(select(RecoveryCase).filter_by(**prod))
        assert new.maturity == "VALIDATED" and new.success_count == new.failure_count == 0
        assert new.version_id != source.version_id and new.graph_node_id != source.graph_node_id
        memory = RecoveryMemoryService(db, prod, target.id)
        assert not await memory.find_by_pattern(source.version_id)
        assert await memory.find_by_pattern(new.version_id) == [new]
        for _ in range(5):
            await memory.record_outcome(new.id, success=True)
        assert new.maturity == "ESTABLISHED"
        similar = (await db.scalars(select(FailurePattern).filter_by(**prod)
                                   .where(FailurePattern.id != target.id))).one()
        broken = AsyncMock()
        broken.search_by_node_id.side_effect = RuntimeError("unavailable")
        assert await neighbors(db, prod, similar, new.version_id, broken) == [(new, 0.0)]
        broken.search_by_node_id.assert_awaited_once()
        assert not await neighbors(db, outside, similar, new.version_id, broken)
        assert not await neighbors(db, prod, similar, source.version_id, broken)
        assert await neighbors(db, prod, similar, new.version_id, None, source=new.id) == [(new, 0.0)]
        for _ in range(2):
            await memory.record_outcome(new.id, success=False)
        assert new.maturity == "VALIDATED"
        retired_id = new.id
    route = f"recovery-memory/{retired_id}/deprecate"
    assert (await client.post(route, headers=headers(outsider))).status_code == 404
    assert (await client.post(route, headers=headers(reviewer))).status_code == 403
    assert (await client.post(route, headers=headers(admin))).json()["maturity"] == "DEPRECATED"
    result = await client.post("broker/execute", headers=headers(admin), json={**body, "recovery_mode": "auto"})
    assert result.json()["attempt_count"] == 1 and result.json()["status"] == "recovery_failed"
    async with sessions() as db:
        audit = await db.scalars(select(AuditEvent).filter_by(**prod, event_type="MEMORY_TRANSITION"))
        assert any(a.detail["to"] == "DEPRECATED" and a.actor_id == admin.id for a in audit)
