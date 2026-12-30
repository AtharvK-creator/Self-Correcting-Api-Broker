"""PostgreSQL acceptance tests. Use the disposable Compose test database only."""
import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.broker.normalization import normalize_request
from app.failures.classifier import classify_failure
from app.failures.patterns import DEFAULT_SCOPE, record
from app.models.events import FailureEvent, FailurePattern, RequestEvent
from app.models.graph import GraphEdge, GraphNode
from app.models.registry import Api

url = os.getenv("DATABASE_URL", "")
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(
    not url.endswith("/broker_test") or os.getenv("APP_ENV") != "testing",
    reason="requires the disposable broker_test database")]


@pytest_asyncio.fixture
async def sessions():
    engine = create_async_engine(url, pool_size=50, max_overflow=0)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def register(db):
    api = Api(**DEFAULT_SCOPE, name=str(uuid.uuid4()), base_url="https://example.org",
              registered_host="example.org")
    db.add(api)
    await db.flush()
    return api.id


def sample(api_id):
    req = normalize_request(correlation_id=uuid.uuid4(), api_id=api_id,
                            endpoint_path="/orders/123?token=hidden", method="GET",
                            headers={}, query_params={}, body={"quantity": 1})
    failure = classify_failure(http_status=401, response_body={"message": "hidden"},
                               error=None, api_id=api_id, endpoint_path=req.endpoint_path,
                               correlation_id=req.correlation_id)
    return req, failure


async def verify(db, api_id, count):
    pattern = (await db.scalars(select(FailurePattern).filter_by(api_id=api_id))).one()
    assert pattern.occurrence_count == count
    assert pattern.fingerprint.startswith("fp_v1_")
    assert pattern.attributes["path"] == "/orders/{id}"
    node = (await db.scalars(select(GraphNode).filter_by(
        node_type="FAILURE_PATTERN", external_id=pattern.fingerprint))).one()
    assert node.id == pattern.graph_node_id
    edge = (await db.scalars(select(GraphEdge).filter_by(
        target_node_id=node.id, edge_type="AFFECTS"))).one()
    assert edge.evidence_count == count
    assert await db.get(GraphNode, edge.source_node_id)
    assert await db.scalar(select(func.count()).select_from(RequestEvent).filter_by(api_id=api_id)) == count
    assert await db.scalar(select(func.count()).select_from(FailureEvent).filter_by(
        failure_pattern_id=pattern.id)) == count


async def test_concurrent(sessions):
    async with sessions.begin() as db:
        api_id = await register(db)
    barrier = asyncio.Barrier(50)

    async def send():
        async with sessions.begin() as db:
            await db.execute(text("SELECT 1"))
            await barrier.wait()
            req, failure = sample(api_id)
            await db.run_sync(record, req, DEFAULT_SCOPE, failure)

    await asyncio.wait_for(asyncio.gather(*(send() for _ in range(50))), timeout=60)
    async with sessions() as db:
        await verify(db, api_id, 50)


async def test_replay_and_rollback(sessions):
    async with sessions() as db:
        api_id = await register(db)
        req, failure = sample(api_id)
        first = await db.run_sync(record, req, DEFAULT_SCOPE, failure)
        replay = await db.run_sync(record, req, DEFAULT_SCOPE, failure)
        assert first.id == replay.id
        await verify(db, api_id, 1)
        await db.rollback()
        assert not await db.scalar(select(FailurePattern).filter_by(api_id=api_id))


async def test_10000(sessions):
    async with sessions() as db:
        api_id = await register(db)
        req, failure = sample(api_id)
        for _ in range(10000):
            req.correlation_id = uuid.uuid4()
            await db.run_sync(record, req, DEFAULT_SCOPE, failure)
        await verify(db, api_id, 10000)


@pytest.mark.parametrize("mode,status,corrected,expected", [
    ("disabled", 429, None, "failure"),
    ("auto", 401, None, "recovery_failed"),
    ("auto", 429, 200, "recovered"),
    ("auto", 429, 503, "recovery_failed"),
    ("manual", 429, None, "recovery_failed"),
    ("auto", 200, None, "success"),
    ("auto", 400, 200, "recovered"),
])
async def test_broker(sessions, monkeypatch, mode, status, corrected, expected):
    from types import SimpleNamespace
    from app.api.v1.broker import broker_execute, BrokerExecuteRequest
    from app.broker.upstream import UpstreamResponse
    from app.models.recovery import RecoveryAttempt, RecoveryCase

    calls = []

    async def upstream(**kw):
        code = status if not calls else corrected
        calls.append(kw)
        assert code
        return UpstreamResponse(status_code=code, headers={}, latency_ms=2,
                                body={"saved": True} if code == 200 else {"error": "unknown field", "token": "hidden"},
                                is_success=code < 400, correlation_id=kw["correlation_id"])

    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    async with sessions() as db:
        api_id = await register(db)
        corr = uuid.uuid4()
        db.info['scope'] = DEFAULT_SCOPE
        req = SimpleNamespace(state=SimpleNamespace(correlation_id=str(corr)))
        payload = BrokerExecuteRequest(api_id=api_id, endpoint_path="/orders/77",
                                       body={"customerId": 123}, recovery_mode=mode)
        result = await broker_execute(payload, req, db)
        assert result.status == expected, result
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as replay:
            await broker_execute(payload, req, db)
        assert replay.value.status_code == 409
        assert len(calls) == result.attempt_count == (2 if corrected else 1)
        assert await db.scalar(select(func.count()).select_from(RequestEvent).filter_by(
            correlation_id=corr)) == len(calls)
        failures = (await db.scalars(select(FailureEvent).filter_by(correlation_id=corr))).all()
        assert len(failures) == int(status >= 400) + int(corrected == 503)
        assert all(e.failure_pattern_id and "hidden" not in str(e.error_detail) for e in failures)
        if corrected:
            attempt = await db.get(RecoveryAttempt, result.recovery_id)
            assert attempt.original_request_event_id and attempt.corrected_request_event_id
            assert attempt.original_request_event_id != attempt.corrected_request_event_id
            if corrected == 200:
                case = await db.get(RecoveryCase, attempt.recovery_case_id)
                assert case.failure_pattern_id == failures[0].failure_pattern_id
                assert case.graph_node_id
                assert case.maturity == ("PROPOSED" if status == 400 else "VALIDATED")
                if status == 400:
                    assert calls[1]["body"] == {"customer_id": 123}
                else:
                    calls.clear()
                    req.state.correlation_id = str(uuid.uuid4())
                    again = await broker_execute(payload, req, db)
                    assert again.status == "recovered"
                    await db.refresh(case)
                    assert case.success_count == 2 and case.reuse_count == 1


@pytest.mark.parametrize("different_app", [False, True])
async def test_scope_and_graph_integrity(sessions, different_app):
    from sqlalchemy.exc import DBAPIError
    from app.graph.service import GraphService
    from app.memory.service import RecoveryMemoryService
    from app.models.recovery import RecoveryCase

    async with sessions() as db:
        api_id = await register(db)
        req, failure = sample(api_id)
        event = await db.run_sync(record, req, DEFAULT_SCOPE, failure)
        other = {**DEFAULT_SCOPE, "environment_id": uuid.UUID(int=4)}
        if different_app:
            from app.models.application import Application, Environment
            app = Application(name=str(uuid.uuid4()), slug=str(uuid.uuid4()))
            env = Environment(application=app, name="staging")
            db.add(env)
            await db.flush()
            other = dict(application_id=app.id, environment_id=env.id)
        with pytest.raises(ValueError):
            await db.run_sync(record, req, other, failure)
        pattern = event.failure_pattern
        other_node = GraphNode(**other, node_type="API", external_id=str(uuid.uuid4()), label="Other")
        db.add(other_node)
        await db.flush()
        graph = await GraphService(db, other).get_neighborhood(context_node_id=pattern.graph_node_id)
        assert not graph
        with pytest.raises(DBAPIError):
            async with db.begin_nested():
                db.add(GraphEdge(**other, source_node_id=other_node.id,
                                 target_node_id=pattern.graph_node_id, edge_type="SIMILAR_TO"))
                await db.flush()
        with pytest.raises(DBAPIError):
            async with db.begin_nested():
                db.add(RecoveryCase(**other, failure_pattern_id=pattern.id,
                                    failure_signature="x", context_signature="y", source="LLM"))
                await db.flush()
        assert not await RecoveryMemoryService(db, other, pattern.id).find_by_pattern()


async def test_atomic_rollback_on_edge_failure(sessions, monkeypatch):
    import app.failures.patterns as patterns
    async with sessions() as db:
        api_id = await register(db)
        req, failure = sample(api_id)
        def fail(*args, **kwargs):
            raise RuntimeError("edge failure")
        monkeypatch.setattr(patterns, "edge", fail)
        with pytest.raises(RuntimeError, match="edge failure"):
            async with db.begin_nested():
                await db.run_sync(record, req, DEFAULT_SCOPE, failure)
        assert not await db.scalar(select(FailurePattern).filter_by(api_id=api_id))
        assert not await db.scalar(select(RequestEvent).filter_by(api_id=api_id))
        assert not await db.scalar(select(GraphNode).filter_by(external_id=str(api_id)))


@pytest.mark.parametrize("tier,reply", [
    ("APPROVAL_REQUIRED", {}), ("NEVER_AUTOMATIC", {}), ("AUTO_ELIGIBLE", {}),
    ("AUTO_ELIGIBLE", {"saved": True})])
async def test_policy_and_provider_outage(sessions, monkeypatch, tier, reply):
    from app.recovery.orchestrator import RecoveryOrchestrator
    from app.broker.upstream import UpstreamResponse
    from app.models.recovery import Policy, AuditEvent
    from unittest.mock import AsyncMock

    async with sessions() as db:
        api_id = await register(db)
        policy = await db.scalar(select(Policy).filter_by(**DEFAULT_SCOPE, action_type="retry_after"))
        policy.tier = tier
        await db.flush()
        req, _ = sample(api_id)
        def offline():
            raise RuntimeError("mock provider offline")
        execute = AsyncMock(return_value=UpstreamResponse(
            status_code=200, headers={}, body=reply, latency_ms=1, is_success=True,
            correlation_id=req.correlation_id))
        monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider", offline)
        monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", execute)
        result = await RecoveryOrchestrator(db).run(
            request=req, original_http_status=429, original_response_body={},
            upstream_error=None, registered_host="example.org")
        assert result.is_success == (tier == "AUTO_ELIGIBLE" and bool(reply))
        assert execute.await_count == int(tier == "AUTO_ELIGIBLE")
        expected = {"APPROVAL_REQUIRED": "APPROVAL_REQUIRED", "NEVER_AUTOMATIC": "CANDIDATE_REJECTED",
                    "AUTO_ELIGIBLE": "RECOVERY_SUCCESS" if reply else "RECOVERY_FAILURE"}[tier]
        assert await db.scalar(select(AuditEvent).filter_by(
            **DEFAULT_SCOPE, correlation_id=req.correlation_id, event_type=expected))
