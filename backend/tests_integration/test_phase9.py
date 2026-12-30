"""Phase 9 exercises full HTTP, scoped PostgreSQL and simulated network boundaries."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.broker.upstream import UpstreamResponse
from app.config import get_settings
from app.models.recovery import ApprovalRequest, CorrectionCandidate, Policy, RecoveryAttempt
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase8 import SPEC


@pytest_asyncio.fixture
async def flow(client, sessions, scopes, monkeypatch):
    own = scopes[0]
    admin, dev, reviewer, outsider = (account(own), account(own, "DEVELOPER"),
                                     account(own, "REVIEWER"), account(scopes[1]))
    async with sessions.begin() as db:
        db.add_all([admin, dev, reviewer, outsider,
                    Policy(**own, action_type="parameter_rename", tier="APPROVAL_REQUIRED")])
    client.headers.update(headers(admin))
    imported = await client.post("integrations/import/openapi", files={"file": ("orders.yaml", SPEC)})
    body = dict(api_id=imported.json()["apis"][0]["api_id"], endpoint_path="/orders/42", method="PUT",
                headers={"Authorization": "Bearer CANARY", "Idempotency-Key": uuid.uuid4().hex},
                body={"accountId": 42})
    calls = []

    async def upstream(**kw):
        calls.append(kw)
        ok = "account_id" in kw["body"]
        return UpstreamResponse(status_code=200 if ok else 400, headers={}, latency_ms=1,
            is_success=ok, correlation_id=kw["correlation_id"], body={"saved": True} if ok else {"error": "unknown field"})

    monkeypatch.setattr(get_settings(), "llm_enabled", False)
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    return own, body, calls, headers(reviewer), headers(dev), headers(outsider)


async def start(client, body):
    result = await client.post("broker/execute", json=body)
    assert result.json()["status"] == "approval_required", result.text
    return "approvals/" + result.json()["approval_id"], result.json()["correlation_id"]


async def test_approval_once(client, flow):
    own, body, calls, reviewer, other, outside = flow
    path, corr = await start(client, body)
    assert len(calls) == 1
    listing, = (await client.get("approvals", headers=reviewer)).json()
    assert listing["correlation_id"] == corr
    preview = await client.get(path, headers=reviewer)
    assert preview.json()["changes"][0]["rename_to"] == "account_id"
    assert "CANARY" not in preview.text and "binding" not in preview.text
    duplicate = await client.post("approvals", json={"candidate_id": listing["candidate_id"]})
    assert duplicate.status_code == 409
    assert (await client.post(path+"/execute", json=body)).status_code == 409
    for actor, status in [(outside, 404), (other, 403), ({}, 403), (reviewer, 200), (reviewer, 409)]:
        response = await client.post(path+"/approve", headers=actor, json={})
        assert response.status_code == status, response.text
    assert (await client.post(path+"/execute", headers=other, json=body)).status_code == 403
    assert (await client.post(path+"/execute", json={**body, "body": {"accountId": 43}})).status_code == 409
    results = await asyncio.gather(*(client.post(path+"/execute", json=body) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
    result = next(r.json() for r in results if r.status_code == 200)
    assert result["status"] == "recovered" and result["attempt_count"] == 2
    assert len(calls) == 2 and calls[1]["body"] == {"account_id": 42}
    assert calls[0]["headers"] == calls[1]["headers"] == body["headers"]
    audit = await client.get("audit/correlation/" + corr)
    assert "CANARY" not in audit.text and "binding" not in audit.text
    events = {e["event_type"] for e in audit.json()["events"]}
    assert {"APPROVAL_SUBMITTED", "APPROVAL_APPROVED", "APPROVAL_CONSUMED", "RECOVERY_SUCCESS"} <= events


@pytest.mark.parametrize("reason", ["reject", "expire", "policy", "proposal"])
async def test_stale_or_rejected(client, sessions, flow, reason):
    own, body, calls, reviewer, *_ = flow
    path, corr = await start(client, body)
    decision = "/reject" if reason == "reject" else "/approve"
    assert (await client.post(path+decision, headers=reviewer, json={})).status_code == 200
    async with sessions.begin() as db:
        approval = await db.get(ApprovalRequest, uuid.UUID(path.split("/")[1]))
        if reason == "expire":
            approval.created_at = datetime.now(timezone.utc) - timedelta(days=2)
        if reason == "policy":
            policy = await db.scalar(select(Policy).filter_by(**own, action_type="parameter_rename"))
            policy.tier = "NEVER_AUTOMATIC"
        if reason == "proposal":
            (await db.get(CorrectionCandidate, approval.candidate_id)).changes = []
    assert (await client.post(path+"/execute", json=body)).status_code == 409
    assert len(calls) == 1


async def test_original_crash(client, flow, monkeypatch):
    own, body, calls, *_ = flow
    async def crash(**kw):
        calls.append(kw)
        raise RuntimeError("simulated crash")
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", crash)
    corr = {"X-Correlation-ID": str(uuid.uuid4())}
    with pytest.raises(RuntimeError):
        await client.post("broker/execute", headers=corr, json=body)
    assert (await client.post("broker/execute", headers=corr, json={**body, "headers": {}})).status_code == 409
    assert (await client.post("broker/execute", json=body)).status_code == 409
    assert len(calls) == 1


async def test_retry_crash(client, flow, sessions, monkeypatch):
    own, body, calls, reviewer, *_ = flow
    path, corr = await start(client, body)
    await client.post(path+"/approve", headers=reviewer, json={})
    async def crash(**kw):
        calls.append(kw)
        raise RuntimeError("simulated crash")
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", crash)
    with pytest.raises(RuntimeError):
        await client.post(path+"/execute", json=body)
    assert (await client.post(path+"/execute", json=body)).status_code == 409
    assert len(calls) == 2
    async with sessions() as db:
        attempt = await db.scalar(select(RecoveryAttempt).filter_by(**own, correlation_id=uuid.UUID(corr)))
        assert attempt.outcome == "DISPATCH_RESERVED" and attempt.upstream_attempt_count == 2


async def test_environment_limits(client, flow, monkeypatch):
    own, body, calls, *_ = flow
    settings = get_settings()
    monkeypatch.setattr(settings, "dispatches_per_minute", 2)
    monkeypatch.setattr(settings, "recoveries_per_minute", 1)
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "model_calls_per_minute", 0)
    monkeypatch.setattr(settings, "request_max_bytes", 1024)
    assert (await client.post("broker/execute", json={**body, "pad": "x"*1200})).status_code == 413
    first = await client.post("broker/execute", json=body)
    assert not first.json()["llm_invoked"] and first.json()["status"] == "approval_required"
    second = await client.post("broker/execute", json={**body, "headers": {}})
    assert second.json()["message"] == "Recovery limit reached"
    assert (await client.post("broker/execute", json={**body, "headers": {}})).status_code == 429
    assert len(calls) == 2


async def test_manual_mode(client, flow, sessions):
    own, body, calls, reviewer, dev, _ = flow
    async with sessions.begin() as db:
        (await db.scalar(select(Policy).filter_by(**own, action_type="parameter_rename"))).tier = "AUTO_ELIGIBLE"
    body["recovery_mode"] = "manual"
    client.headers.update(dev)
    path, _ = await start(client, body)
    assert (await client.post(path+"/approve", headers=reviewer, json={})).status_code == 200
    assert (await client.post(path+"/execute", json=body)).json()["status"] == "recovered"
    assert len(calls) == 2


async def test_automatic_retry_crash(client, flow, sessions, monkeypatch):
    own, body, calls, *_ = flow
    async with sessions.begin() as db:
        (await db.scalar(select(Policy).filter_by(**own, action_type="parameter_rename"))).tier = "AUTO_ELIGIBLE"

    async def interrupted(**kw):
        calls.append(kw)
        raise RuntimeError("connection interrupted after dispatch")

    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", interrupted)
    corr = uuid.uuid4()
    request_headers = {"X-Correlation-ID": str(corr)}
    with pytest.raises(RuntimeError):
        await client.post("broker/execute", headers=request_headers, json=body)
    replay = await client.post("broker/execute", headers=request_headers, json=body)
    assert replay.status_code == 409 and len(calls) == 2
    async with sessions() as db:
        attempt = await db.scalar(select(RecoveryAttempt).filter_by(**own, correlation_id=corr))
        assert attempt.outcome == "DISPATCH_RESERVED"
        assert attempt.upstream_attempt_count == 2 and not attempt.recovery_case_id
