"""Isolated Phase 14 trials. No external network or model access."""
import json
import uuid

from sqlalchemy import select

from app.broker.upstream import UpstreamExecutionError
from app.config import get_settings
from app.models.recovery import RecoveryCase
from app.recovery.llm.base import LLMCandidate, LLMInvocationResult
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase13 import install, response, transport


async def test_graph_transfer(client, sessions, scopes, monkeypatch):
    """Train four distinct aliases. Hold out a new shape for each and ablate retrieval."""
    scope = scopes[0]
    api = await install(client, sessions, scope)
    reviewer = account(scope, "REVIEWER")
    async with sessions.begin() as db:
        db.add(reviewer)
    settings = get_settings()
    monkeypatch.setattr(settings, "model_calls_per_minute", 32)
    aliases = ("buyerRef", "clientRef", "legacyAccount", "memberNumber")
    calls = []

    async def upstream(**kw):
        calls.append(kw["body"])
        if "account_id" not in kw["body"]:
            return response(kw, 400, {"error": "unknown field"})
        return response(kw, 200, {"saved": True})

    transport(monkeypatch, upstream)
    for i, alias in enumerate(aliases):
        class Teacher:
            async def generate_candidates(self, **kwargs):
                edit = {"field": alias, "rename_to": "account_id", "location": "body"}
                return LLMInvocationResult([LLMCandidate("parameter_rename", [edit], "fixture", .85)],
                                           1, 1, 1, True, model_provider="mock", model_version="aliases-v1")

        monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider", Teacher)
        # Ensure three irrelevant cases have higher raw confidence than the fourth.
        for n in range(6 if i < 3 else 5):
            payload = dict(api_id=api, endpoint_path="/orders/10", method="PUT", body={alias: n+1})
            r = await client.post("broker/execute", json=payload)
            assert r.json()["status"] == "recovered", r.text
            assert calls[-1] == {"account_id": n+1}

    async with sessions() as db:
        learned = (await db.scalars(select(RecoveryCase).filter_by(**scope))).all()
        assert len(learned) == 4 and all(c.maturity == "ESTABLISHED" for c in learned)
        assert min(learned, key=lambda c: c.confidence).correction["changes"][0]["field"] == aliases[-1]

    monkeypatch.setattr(settings, "llm_enabled", False)

    async def no_graph(*args, **kwargs):
        return []

    for i, alias in enumerate(aliases):
        body = {alias: 501+i, "profile": {"reference": f"held-{i}"}}
        payload = dict(api_id=api, endpoint_path=f"/orders/{93+i}", method="PUT", body=body)
        calls.clear()
        with monkeypatch.context() as control:
            control.setattr("app.recovery.orchestrator.neighbors", no_graph)
            baseline = await client.post("broker/execute", json=payload)
            assert baseline.json()["status"] == "recovery_failed" and calls == [body]
            trace = (await client.get("graph/executions/"+baseline.json()["correlation_id"])).json()
            assert not trace["candidates"] and not trace["attempt"]["llm"]
        proposal = (await client.post("broker/execute", json=payload)).json()
        assert proposal["status"] == "approval_required" and calls == [body, body]
        path = "approvals/" + proposal["approval_id"]
        review = (await client.get(path)).json()
        assert review["changes"] == [{"field": alias, "location": "body", "rename_to": "account_id"}]
        trace = (await client.get("graph/executions/"+proposal["correlation_id"])).json()
        assert trace["candidates"][0]["signals"]["graph_similarity"] > 0
        assert trace["candidates"][0]["signals"]["historical_success"] == 0
        assert (await client.post(path+"/approve", headers=headers(reviewer), json={})).status_code == 200
        result = (await client.post(path+"/execute", json=payload)).json()
        assert result["status"] == "recovered" and len(calls) == 3
        assert calls[-1] == {"account_id": 501+i, "profile": body["profile"]}
    print("GRAPH14", "4 held-out shapes, no graph 0/4, graph 4/4 reviewed transfers")


async def test_timeout_replay_boundary(client, sessions, scopes, monkeypatch):
    api = await install(client, sessions, scopes[0])
    calls = []

    async def timeout(**kw):
        calls.append(kw)
        raise UpstreamExecutionError("Upstream request timed out")

    transport(monkeypatch, timeout)
    for method, mode, count in [("POST", "auto", 1), ("PATCH", "manual", 1),
                                ("PUT", "disabled", 1), ("PUT", "auto", 2)]:
        calls.clear()
        payload = dict(api_id=api, endpoint_path="/orders/44", method=method,
                       headers={"Idempotency-Key": str(uuid.uuid4())},
                       recovery_mode=mode, body={"account_id": 4})
        result = (await client.post("broker/execute", json=payload)).json()
        assert len(calls) == count and not result["llm_invoked"] and not result["approval_id"]
        assert result["status"] in ("failure", "recovery_failed")
        assert calls[-1] == calls[0]
        trace = (await client.get("graph/executions/"+result["correlation_id"])).json()
        if method != "PUT":
            assert any(x["event"] == "TIMEOUT_REPLAY_BLOCKED" for x in trace["audit"])
        assert len(trace["requests"]) == count
    assert (await client.get("recovery-memory")).json() == []


async def test_integer_requires_policy(client, sessions, scopes, monkeypatch):
    api = await install(client, sessions, scopes[0])
    calls = []

    async def mismatch(**kw):
        calls.append(kw["body"])
        if type(kw["body"]["account_id"]) is int:
            return response(kw, 200, {"saved": True})
        return response(kw, 422, {"error": "type error"})

    transport(monkeypatch, mismatch)
    payload = dict(api_id=api, endpoint_path="/orders/5", method="PUT", body={"account_id": "2783491"})
    result = (await client.post("broker/execute", json=payload)).json()
    assert len(calls) == 1 and result["status"] == "approval_required"
    proposal = (await client.get("approvals/"+result["approval_id"])).json()
    assert proposal["action"] == "normalize_field_type" and "2783491" not in json.dumps(proposal)
    reviewer = account(scopes[0], "REVIEWER")
    async with sessions.begin() as db:
        db.add(reviewer)
    path = "approvals/" + result["approval_id"]
    assert (await client.post(path+"/approve", headers=headers(reviewer), json={})).status_code == 200
    altered = dict(payload, body={"account_id": "1"})
    assert (await client.post(path+"/execute", json=altered)).status_code == 409
    assert (await client.post(path+"/execute", json=payload)).json()["status"] == "recovered"
    assert calls == [{"account_id": "2783491"}, {"account_id": 2783491}]
