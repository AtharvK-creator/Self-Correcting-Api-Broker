"""Local ASGI and disposable PostgreSQL. Simulate an upstream commit just past deadline."""
from types import SimpleNamespace
import uuid

import pytest

from app.broker import resilience
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import client, scopes
from tests_integration.test_phase13 import response, transport
from tests_integration.test_phase15 import setup


@pytest.mark.parametrize("mode", ["original", "repair", "retry"])
async def test_late_commit_is_uncertain_and_never_learned(client, sessions, scopes, monkeypatch, mode):
    payload, *_ = await setup(client, sessions, scopes)
    if mode != "repair":
        payload["body"] = {"account_id": 13}
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(resilience, "time", SimpleNamespace(monotonic=lambda: clock.now))
    calls, committed = [], []

    async def upstream(**kw):
        calls.append(kw)
        if len(calls) == 1 and mode != "original":
            return response(kw, 429 if mode == "retry" else 400, {"error": "unknown field"})
        committed.append(kw["body"])
        clock.now += 601 if mode == "original" else 5.01
        return response(kw, 200, {"saved": True})

    transport(monkeypatch, upstream)
    corr = {"X-Correlation-ID": str(uuid.uuid4())}
    result = (await client.post("broker/execute", json=payload, headers=corr)).json()
    n = 1 if mode == "original" else 2
    assert result["attempt_count"] == len(calls) == n
    assert result["status"] == ("failure" if n == 1 else "recovery_failed")
    assert "uncertain" in result["message"] and not result["response_body"]
    assert (await client.post("broker/execute", json=payload, headers=corr)).status_code == 409
    assert committed == [{"account_id": 13}] and len(calls) == n
    row, = (await client.get("operations")).json()
    assert row["attempt"] == n and row["state"] == "uncertain"
    assert (await client.get("recovery-memory")).json() == []
