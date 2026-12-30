"""Run only in the disposable PostgreSQL integration stack."""
import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.auth.jwt import hash_password
from app.failures.lifecycle import Conflict, merge, split
from app.failures.patterns import DEFAULT_SCOPE, edge, record
from app.graph.service import GraphService
from app.main import app
from app.models.application import Application, Environment
from app.models.events import FailureEvent, FailurePattern
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import AuditEvent
from app.models.users import User
from tests_integration.test_patterns import pytestmark, register, sample, sessions

ADMIN = uuid.uuid4()


async def observe(db, api, field="quantity", *, path=None, headers=None):
    req, failure = sample(api)
    req.body = {field: 1}
    req.headers = headers or {}
    if path:
        req.endpoint_path = path
    return await db.run_sync(record, req, DEFAULT_SCOPE, failure)


@pytest.mark.parametrize("other_app", [True, False])
async def test_repository_and_database_reject_cross_scope(sessions, other_app):
    async with sessions() as db:
        other = {**DEFAULT_SCOPE, "environment_id": uuid.UUID(int=4)}
        if other_app:
            env = Environment(application=Application(name=str(uuid.uuid4()), slug=str(uuid.uuid4())),
                              name="development")
            db.add(env)
            await db.flush()
            other = dict(application_id=env.application_id, environment_id=env.id)
        a, b, c = [GraphNode(**scope, node_type="API", external_id=str(uuid.uuid4()), label="test")
                   for scope in (DEFAULT_SCOPE, other, DEFAULT_SCOPE)]
        db.add_all([a, b, c])
        await db.flush()
        with pytest.raises(ValueError, match="Graph endpoints"):
            await db.run_sync(edge, DEFAULT_SCOPE, a.id, b.id, "DEPENDS_ON")
        with pytest.raises(ValueError, match="Graph endpoints"):
            await GraphService(db)._get_or_create_edge(
                source_node_id=b.id, target_node_id=a.id, edge_type="DEPENDS_ON")
        for target, scope in [(b, DEFAULT_SCOPE), (c, other)]:
            with pytest.raises(IntegrityError) as exc:
                async with db.begin_nested():
                    db.add(GraphEdge(**scope, source_node_id=a.id, target_node_id=target.id,
                                     edge_type="DEPENDS_ON"))
                    await db.flush()
            assert exc.value.orig.sqlstate == "23503"
        await db.run_sync(edge, DEFAULT_SCOPE, a.id, c.id, "DEPENDS_ON")
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                await db.execute(text("UPDATE graph_edges SET target_node_id=:b WHERE source_node_id=:a"),
                                 {"a": a.id, "b": b.id})


async def test_merge_keeps_evidence_and_routes_chains(sessions):
    async with sessions.begin() as db:
        api = await register(db)
        original = await observe(db, api)
        a = original.failure_pattern
        b = (await observe(db, api, "amount")).failure_pattern
        c = (await observe(db, api, "units")).failure_pattern
        for other in [a, (await observe(db, api, path="/billing/12")).failure_pattern]:
            with pytest.raises(Conflict):
                await db.run_sync(merge, DEFAULT_SCOPE, ADMIN, a.id, other.id)
        await db.run_sync(merge, DEFAULT_SCOPE, ADMIN, a.id, b.id)
        assert a.status == "MERGED" and b.occurrence_count == 2
        assert b.first_seen_at == a.first_seen_at
        await db.run_sync(merge, DEFAULT_SCOPE, ADMIN, b.id, c.id)
        assert (await observe(db, api)).failure_pattern_id == c.id
        assert c.occurrence_count == 4
        await db.refresh(original)
        assert original.failure_pattern_id == a.id
        with pytest.raises(Conflict):
            await db.run_sync(merge, DEFAULT_SCOPE, ADMIN, c.id, a.id)
        assert await db.scalar(select(GraphEdge).filter_by(
            source_node_id=a.graph_node_id, target_node_id=b.graph_node_id, edge_type="MERGED_INTO"))
        assert await db.scalar(select(func.count()).select_from(AuditEvent).filter_by(
            actor_id=ADMIN, event_type="PATTERN_MERGED")) >= 2


async def test_split_is_forward_only(sessions):
    async with sessions.begin() as db:
        api = await register(db)
        first = await observe(db, api, headers={"X-Schema": "earlier"})
        parent = first.failure_pattern
        with pytest.raises(Conflict):
            await db.run_sync(split, DEFAULT_SCOPE, ADMIN, parent.id, "X-Api-Key")
        decision = await db.run_sync(split, DEFAULT_SCOPE, ADMIN, parent.id, "X-Schema")
        with pytest.raises(Conflict):
            await db.run_sync(split, DEFAULT_SCOPE, ADMIN, parent.id, "X-Version")
        assert (await observe(db, api)).failure_pattern_id == parent.id
        child = (await observe(db, api, headers={"x-schema": "private"})).failure_pattern
        assert child.fingerprint == decision["new_fingerprint"]
        assert child.fingerprint.startswith("fp_v2_") and child.id != parent.id
        assert (await observe(db, api, headers={"X-SCHEMA": "other"})).failure_pattern_id == child.id
        assert parent.occurrence_count == child.occurrence_count == 2
        assert first.failure_pattern_id == parent.id
        assert "private" not in str(child.attributes)
        assert await db.scalar(select(GraphEdge).filter_by(
            edge_type="SPLIT_FROM", source_node_id=child.graph_node_id,
            target_node_id=parent.graph_node_id))


async def test_concurrent_merge_and_ingestion(sessions):
    async with sessions.begin() as db:
        api = await register(db)
        a = (await observe(db, api)).failure_pattern
        b = (await observe(db, api, "units")).failure_pattern

    async def change(src, dst):
        try:
            async with sessions.begin() as db:
                await db.run_sync(merge, DEFAULT_SCOPE, ADMIN, src, dst)
            return True
        except Conflict:
            return False

    async def send():
        async with sessions.begin() as db:
            await observe(db, api)

    results = await asyncio.wait_for(asyncio.gather(
        change(a.id, b.id), change(b.id, a.id), *(send() for _ in range(12))), 30)
    assert sum(results[:2]) == 1
    async with sessions() as db:
        active = (await db.scalars(select(FailurePattern).filter_by(api_id=api, status="ACTIVE"))).one()
        assert active.occurrence_count == 14
        assert await db.scalar(select(func.count()).select_from(FailureEvent).where(
            FailureEvent.failure_pattern_id.in_([a.id, b.id]))) == 14


async def test_admin_api(sessions):
    password = uuid.uuid4().hex
    hashed = hash_password(password)
    async with sessions.begin() as db:
        api = await register(db)
        a = (await observe(db, api)).failure_pattern
        b = (await observe(db, api, "amount")).failure_pattern
        accounts = [User(username=uuid.uuid4().hex, email=uuid.uuid4().hex+"@example.org",
                         hashed_password=hashed, role=role, default_application_id=uuid.UUID(int=1),
                         default_environment_id=uuid.UUID(int=env))
                    for role, env in [("DEVELOPER", 3), ("ADMIN", 4), ("ADMIN", 3)]]
        db.add_all(accounts)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://testserver/api/v1/") as client:
        path = f"failure-patterns/{a.id}/merge"
        body = {"target_id": str(b.id)}
        assert (await client.post(path, json=body)).status_code == 401
        assert (await client.post("auth/register", json=dict(username="guest", email="guest@example.org",
                 role="ADMIN", password=password))).status_code == 422
        for user, expected in zip(accounts, (403, 404, 200)):
            login = await client.post("auth/token", data={"username": user.username, "password": password})
            assert login.status_code == 200
            client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            result = await client.post(path, json=body)
            assert result.status_code == expected, result.text
        assert result.json()["occurrence_count"] == 2
        listed = (await client.get("failure-patterns?limit=100")).json()
        assert any(row["id"] == str(a.id) and row["status"] == "MERGED" for row in listed)
        split_result = await client.post(f"failure-patterns/{b.id}/split",
                                         json={"header_present": "X-Revision"})
        assert split_result.status_code == 200
        assert (await client.post(path, json=body)).status_code == 409
        logs = (await client.get("failure-patterns/audit")).json()
        assert any(log["actor_id"] == str(accounts[-1].id) and log["detail"]["source_id"] == str(a.id)
                   for log in logs)


async def test_rollback_and_deferred_checks(sessions, monkeypatch):
    async with sessions() as db:
        api = await register(db)
        a = (await observe(db, api)).failure_pattern
        b = (await observe(db, api, "units")).failure_pattern
        actor = uuid.uuid4()

        def fail(*args, **kwargs):
            raise RuntimeError("injected failure")

        monkeypatch.setattr("app.failures.lifecycle.edge", fail)
        with pytest.raises(RuntimeError, match="injected"):
            async with db.begin_nested():
                await db.run_sync(merge, DEFAULT_SCOPE, actor, a.id, b.id)
        await db.refresh(a)
        await db.refresh(b)
        assert a.status == "ACTIVE" and b.occurrence_count == 1
        assert not await db.scalar(select(AuditEvent).filter_by(actor_id=actor))
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                a.status = "MERGED"
                await db.flush()
                await db.execute(text("SET CONSTRAINTS check_merged_status IMMEDIATE"))


async def test_concurrent_split_first_observation(sessions):
    async with sessions.begin() as db:
        api = await register(db)
        parent = (await observe(db, api)).failure_pattern
        await db.run_sync(split, DEFAULT_SCOPE, ADMIN, parent.id, "X-Revision")

    async def send(index):
        async with sessions.begin() as db:
            child = await observe(db, api, headers={"X-Revision": str(index)})
            return child.failure_pattern_id

    ids = await asyncio.wait_for(asyncio.gather(*(send(i) for i in range(12))), timeout=30)
    assert len(set(ids)) == 1
    async with sessions() as db:
        child = await db.get(FailurePattern, ids[0])
        assert child.occurrence_count == 12
        assert await db.scalar(select(func.count()).select_from(GraphEdge).filter_by(
            source_node_id=child.graph_node_id, edge_type="SPLIT_FROM")) == 1


async def test_console_admin_provisioning(sessions):
    from scripts.create_pattern_admin import create
    from app.auth.jwt import verify_password
    name = uuid.uuid4().hex
    password = uuid.uuid4().hex
    async with sessions() as db:
        await create(db, name, name+"@example.org", password, "default-application", "production")
        await db.flush()
        user = await db.scalar(select(User).filter_by(username=name))
        assert user.role == "ADMIN" and verify_password(password, user.hashed_password)
        assert user.default_environment_id == DEFAULT_SCOPE["environment_id"]
        with pytest.raises(ValueError):
            await create(db, name, name+"@example.org", password, "default-application", "production")
