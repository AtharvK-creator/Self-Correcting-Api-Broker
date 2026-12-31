"""Real import, execution, audit and learning with only the upstream stubbed."""
import json
import uuid

import pytest
from sqlalchemy import select

from app.models.recovery import AuditEvent, RecoveryCase
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import client, scopes
from tests_integration.test_phase13 import install, transport, response, SPEC


@pytest.mark.parametrize("shape,bad,good", [
    ({"format": "date"}, "2026-02-30", "2026-02-28"),
    ({"pattern": "^[A-Z]+$"}, "123", "ABC"),
    ({"pattern": "^(x|y)+$"}, "xy", None),
])
async def test_receipt_lifecycle(client, sessions, scopes, monkeypatch, shape, bad, good):
    spec = SPEC.replace(b"required: [saved]", b"required: [receipt]").replace(
        b"properties: {saved: {type: boolean}}",
        b"properties: {receipt: " + json.dumps({"type": "string", **shape}).encode() + b"}")
    monkeypatch.setattr("tests_integration.test_phase13.SPEC", spec)
    scope = scopes[0]
    api = await install(client, sessions, scope)
    invalid = "response_schema_mismatch" if good else "unconfirmed"
    calls = []

    async def memory():
        async with sessions() as db:
            return (await db.execute(select(RecoveryCase.id, RecoveryCase.success_count,
                        RecoveryCase.failure_count, RecoveryCase.maturity).filter_by(**scope))).all()

    async def execute(value, expected, *, original=False, status=200):
        calls.clear()

        async def upstream(**kw):
            calls.append(kw["body"])
            if not original and len(calls) == 1:
                return response(kw, 400, {"error": "unknown field"})
            return response(kw, status, {"receipt": value, **({"saved": True} if original else {})})

        transport(monkeypatch, upstream)
        corr = uuid.uuid4()
        payload = dict(api_id=api, endpoint_path="/orders/13", method="PUT", body={"accountId": 13})
        header = {"X-Correlation-ID": str(corr)}
        reply = await client.post("broker/execute", json=payload, headers=header)
        assert reply.status_code == 200
        data = reply.json()
        assert data["attempt_count"] == len(calls) == (1 if original else 2)
        if not original:
            assert calls[-1] == {"account_id": 13}
        trace = (await client.get(f"graph/executions/{corr}")).json()
        assert trace["requests"][-1]["verification"] == expected
        async with sessions() as db:
            wins = (await db.scalars(select(AuditEvent.id).filter_by(
                **scope, correlation_id=corr, event_type="RECOVERY_SUCCESS"))).all()
        assert len(wins) == int(expected == "verified")
        if expected == "verified":
            assert data["status"] == "recovered" and not data["reconciliation_required"]
            return
        assert data["status"] == ("accepted" if status == 202 else "failure" if original else "recovery_failed")
        assert data["reconciliation_required"] and "Reconcile" in data["message"]
        items = (await client.get("operations")).json()
        row, = [r for r in items if r["correlation_id"] == str(corr)]
        assert row["attempt"] == len(calls)
        assert row["state"] == ("pending" if status == 202 else "uncertain")
        count = len(calls)
        assert (await client.post("broker/execute", json=payload, headers=header)).status_code == 409
        assert len(calls) == count

    await execute(bad, invalid, original=True)
    await execute(bad, invalid)
    await execute(bad, "pending", status=202)
    assert not await memory()
    if good:
        await execute(good, "verified")
        before = await memory()
        assert len(before) == 1 and before[0].success_count == 1
        await execute(bad, invalid)
        await execute(bad, "pending", status=202)
        assert await memory() == before
