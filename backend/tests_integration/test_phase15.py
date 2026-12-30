import asyncio
from datetime import datetime, timezone, timedelta
import uuid

import pytest
from sqlalchemy import select

from app.broker.upstream import UpstreamExecutionError
from app.config import get_settings, VerificationRule
from app.models.registry import ApiEndpoint, ApiVersion
from app.models.recovery import AuditEvent, RecoveryCase
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase13 import install, transport, response


async def setup(client, sessions, scopes):
    api = await install(client, sessions, scopes[0])
    reviewer = account(scopes[0], "REVIEWER")
    outsider = account(scopes[1])
    async with sessions.begin() as db:
        db.add_all([reviewer, outsider])
        version = await db.scalar(select(ApiVersion.id).join(ApiEndpoint, ApiEndpoint.id == ApiVersion.endpoint_id)
                                  .where(ApiEndpoint.api_id == uuid.UUID(api)))
    return dict(api_id=api, method="PUT", endpoint_path="/orders/13", body={"accountId": 13}), headers(reviewer), headers(outsider), str(version)


@pytest.mark.parametrize("number", [1, 2])
async def test_interrupted(client, sessions, scopes, monkeypatch, number):
    payload, reviewer, outsider, _ = await setup(client, sessions, scopes)
    sent = []
    corr = {"X-Correlation-ID": str(uuid.uuid4())}

    async def crash(**kw):
        sent.append(kw)
        if len(sent) == number:
            raise RuntimeError("after upstream commit")
        return response(kw, 400, {"error": "unknown field"})

    transport(monkeypatch, crash)
    with pytest.raises(RuntimeError):
        await client.post("broker/execute", json=payload, headers=corr)
    assert (await client.get("operations")).json() == []
    # Move the projection clock, never edit the immutable ledger.
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(minutes=5)

    monkeypatch.setattr("app.api.v1.operations.datetime", Later)
    row, = (await client.get("operations")).json()
    assert row["attempt"] == number and row["state"] == "uncertain"
    assert (await client.get("analytics/operations")).json()["uncertain"] == 1
    assert (await client.get("operations", headers=outsider)).json() == []
    path = "operations/" + row["id"] + "/resolve"
    decision = dict(outcome="unresolved", evidence=str(uuid.uuid4()))
    assert (await client.post(path, json=decision)).status_code == 403
    assert (await client.post(path, json=decision, headers=outsider)).status_code == 409
    assert (await client.post(path, json=decision, headers=reviewer)).status_code == 200
    decision["outcome"] = "confirmed_success"
    results = await asyncio.gather(*(client.post(path, json=decision, headers=reviewer) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert (await client.get("operations")).json() == []
    assert (await client.post("broker/execute", json=payload, headers=corr)).status_code == 409
    assert len(sent) == number and (await client.get("recovery-memory")).json() == []


@pytest.mark.parametrize("final", ["confirmed_success", "confirmed_failure", "pending", "expired"])
async def test_pending(client, sessions, scopes, monkeypatch, final):
    payload, reviewer, _, version = await setup(client, sessions, scopes)
    rule = VerificationRule(success={"result.done": True}, failure={"result.failed": True},
                            status_path="/jobs/{correlation_id}")
    monkeypatch.setattr(get_settings(), "verification_rules", {version: rule})
    corrected = final in ("confirmed_success", "pending")
    sent = []

    async def upstream(**kw):
        sent.append(kw)
        if corrected and len(sent) == 1:
            return response(kw, 400, {"error": "unknown field"})
        return response(kw, 202, {"location": "https://untrusted.invalid/"})

    async def status(**kw):
        assert kw["method"] == "GET" and kw["body"] is None and not kw["headers"]
        assert kw["url"] == "https://orders.example.org/jobs/" + str(sent[0]["correlation_id"])
        return response(kw, 200, dict(correlation_id="wrong" if final == "pending" else str(kw["correlation_id"]),
                                      result={"done": True, "failed": final == "confirmed_failure"}))

    transport(monkeypatch, upstream)
    monkeypatch.setattr("app.api.v1.operations.execute_upstream", status)
    assert (await client.post("broker/execute", json=payload)).json()["status"] == "accepted"
    if final == "expired":
        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(days=2)
        monkeypatch.setattr("app.api.v1.operations.datetime", Later)
    row, = (await client.get("operations")).json()
    assert row["attempt"] == 1 + corrected
    path = "operations/" + row["id"] + "/poll"
    poll = await client.post(path, headers=reviewer)
    if final == "expired":
        assert poll.status_code == 409 and row["state"] == "expired"
    else:
        assert poll.json()["outcome"] == final
        assert (await client.post(path, headers=reviewer)).status_code == (429 if final == "pending" else 409)
    assert bool((await client.get("operations")).json()) == (final in {"pending", "expired"})
    assert not (await client.get("recovery-memory")).json()


async def test_circuit(client, sessions, scopes, monkeypatch):
    payload, _, _, _ = await setup(client, sessions, scopes)
    payload["recovery_mode"] = "disabled"
    monkeypatch.setattr(get_settings(), "circuit_failures", 2)
    monkeypatch.setattr(get_settings(), "circuit_seconds", 1)
    calls = []

    async def upstream(**kw):
        calls.append(kw)
        if len(calls) <= 2:
            raise UpstreamExecutionError("timeout")
        await asyncio.sleep(.2)
        return response(kw, 200, {"saved": True})

    transport(monkeypatch, upstream)
    async def send():
        return await client.post("broker/execute", json=payload)
    for _ in range(2):
        assert (await send()).json()["status"] == "failure"
    assert (await send()).status_code == 503 and len(calls) == 2
    await asyncio.sleep(1.1)
    assert sorted(r.status_code for r in await asyncio.gather(send(), send())) == [200, 503]
    assert (await send()).json()["status"] == "success" and len(calls) == 4


async def test_backpressure(client, sessions, scopes, monkeypatch):
    payload, _, _, _ = await setup(client, sessions, scopes)
    payload["body"] = {"account_id": 13}
    sent = []

    async def upstream(**kw):
        sent.append(kw)
        result = response(kw, 429, {})
        result.headers["Retry-After"] = "30"
        return result

    transport(monkeypatch, upstream)
    r = await client.post("broker/execute", json=payload)
    assert r.json()["status"] == "recovery_failed" and not r.json()["llm_invoked"]
    r = await client.post("broker/execute", json=payload)
    assert r.status_code == 503 and int(r.headers["Retry-After"]) >= 29 and len(sent) == 1


async def test_memory_gate(client, sessions, scopes, monkeypatch):
    payload, _, _, version = await setup(client, sessions, scopes)
    rule = VerificationRule(success={"receipt.complete": True}, failure={"receipt.rejected": True})
    monkeypatch.setattr(get_settings(), "verification_rules", {version: rule})
    receipt = {}

    async def upstream(**kw):
        if "accountId" in kw["body"]:
            return response(kw, 400, {"error": "unknown field"})
        return response(kw, 200, {"saved": True, "receipt": receipt})

    transport(monkeypatch, upstream)
    for receipt in ({"complete": True}, {"complete": 1}, {"complete": True, "rejected": True}, {}):
        r = (await client.post("broker/execute", json=payload)).json()
        assert (r["status"] == "recovered") == (receipt.get("complete") is True and not receipt.get("rejected"))
        async with sessions() as db:
            cases = (await db.scalars(select(RecoveryCase).filter_by(**scopes[0]))).all()
            assert sum(case.success_count for case in cases) == 1
            wins = (await db.scalars(select(AuditEvent).filter_by(**scopes[0], event_type="RECOVERY_SUCCESS"))).all()
            assert len(wins) == 1


async def test_budget_is_per_api(client, sessions, scopes, monkeypatch):
    payload, _, _, _ = await setup(client, sessions, scopes)
    calls = []

    async def upstream(**kw):
        calls.append(kw)
        if "accountId" in kw["body"]:
            return response(kw, 400, {"error": "unknown field"})
        return response(kw, 200, {"saved": True})

    transport(monkeypatch, upstream)
    async with sessions.begin() as db:
        for i in range(get_settings().api_retries_per_minute):
            db.add(AuditEvent(**scopes[0], correlation_id=uuid.uuid4(), event_type="CANDIDATE_SELECTED",
                              detail={"api_id": payload["api_id"] if i else str(uuid.uuid4())}))
    assert (await client.post("broker/execute", json=payload)).json()["status"] == "recovered"
    result = (await client.post("broker/execute", json=payload)).json()
    assert result["message"] == "API correction budget exhausted" and len(calls) == 3


@pytest.mark.parametrize("hint,deadline,expected", [(None, 65, 1), ("1", 65, 2), ("3", 1, 1)])
async def test_availability(client, sessions, scopes, monkeypatch, hint, deadline, expected):
    payload, _, _, _ = await setup(client, sessions, scopes)
    payload["body"] = {"account_id": 13}
    monkeypatch.setattr(get_settings(), "request_deadline_seconds", deadline)
    calls = []

    async def upstream(**kw):
        calls.append(asyncio.get_running_loop().time())
        if len(calls) == 2:
            return response(kw, 200, {"saved": True})
        result = response(kw, 503, {})
        if hint:
            result.headers["retry-after"] = hint
        return result

    transport(monkeypatch, upstream)
    result = (await client.post("broker/execute", json=payload)).json()
    assert len(calls) == expected
    if expected == 2:
        assert calls[1] - calls[0] >= 1 and result["status"] == "recovered"
    else:
        assert result["status"] == "recovery_failed" and not result["llm_invoked"]
