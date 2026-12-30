"""Authenticated ASGI broker + real isolated PostgreSQL. No live upstream or external model."""
import json
import pytest
from sqlalchemy import select

from app.broker.upstream import UpstreamExecutionError
from app.config import get_settings
from app.evaluation.scenarios import CATEGORIES
from app.models.recovery import RecoveryCase
from app.recovery.llm.base import LLMCandidate, LLMInvocationResult
from tests_integration.resilience_cases import ALIASES, cases
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase13 import install, response, transport


async def teach(client, api, monkeypatch):
    async def teacher_upstream(**kw):
        if "account_id" in kw["body"]:
            return response(kw, 200, {"saved": True})
        return response(kw, 400, {"error": "unknown field"})

    transport(monkeypatch, teacher_upstream)
    monkeypatch.setattr(get_settings(), "model_calls_per_minute", 30)
    for alias in ALIASES:
        class Teacher:
            async def generate_candidates(self, **kwargs):
                edit = {"field": alias, "rename_to": "account_id", "location": "body"}
                return LLMInvocationResult([LLMCandidate("parameter_rename", [edit], "fixture", .85)],
                                           1, 1, 1, True, model_provider="mock", model_version="fixture")
        monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider", Teacher)
        for n in range(1, 6):
            payload = dict(api_id=api, endpoint_path="/orders/1", method="PUT", body={alias: n})
            assert (await client.post("broker/execute", json=payload)).json()["status"] == "recovered"


@pytest.mark.parametrize("category", CATEGORIES)
async def test_matrix(client, sessions, scopes, monkeypatch, category):
    scope = scopes[0]
    api = await install(client, sessions, scope, integer_policy=True)
    reviewer = account(scope, "REVIEWER")
    async with sessions.begin() as db:
        db.add(reviewer)
    if category == "graph":
        # 20 setup and 16 reviewed transfers share a single controlled minute.
        monkeypatch.setattr(get_settings(), "api_retries_per_minute", 36)
        await teach(client, api, monkeypatch)
    monkeypatch.setattr(get_settings(), "llm_enabled", False)
    checked = wins = sent = 0
    for row in cases():
        if row.category != category:
            continue
        calls = []

        async def upstream(**kw):
            calls.append(kw)
            reply = row.first if len(calls) == 1 else row.second
            if isinstance(reply.status, str):
                raise UpstreamExecutionError(reply.status)
            result = response(kw, reply.status, reply.body)
            if reply.retry_after is not None:
                result.headers["Retry-After"] = reply.retry_after
            return result

        transport(monkeypatch, upstream)
        payload = dict(api_id=api, endpoint_path=row.path, method=row.method, body=row.body, query_params=row.query)
        r = await client.post("broker/execute", json=payload)
        assert r.status_code == 200, (row.id, r.text)
        result = r.json()
        if row.review:
            assert result["status"] == "approval_required" and len(calls) == 1, (row.id, result)
            trace = (await client.get("graph/executions/" + result["correlation_id"])).json()
            assert trace["candidates"][0]["signals"]["graph_similarity"] > 0
            path = "approvals/" + result["approval_id"]
            assert (await client.post(path+"/approve", headers=headers(reviewer), json={})).status_code == 200
            executed = await client.post(path+"/execute", json=payload)
            assert executed.status_code == 200, (row.id, executed.text)
            result = executed.json()
        assert result["status"] == row.expected and not result["llm_invoked"], (row.id, result)
        assert len(calls) == 1 + int(row.second is not None), row.id
        for call, expected in zip(calls, [row.body, row.corrected]):
            assert call["method"] == row.method and call["url"] == "https://orders.example.org" + row.path
            assert call["query_params"] == row.query and not call["headers"]
            assert json.dumps(call["body"], sort_keys=True) == json.dumps(expected, sort_keys=True), row.id
        checked += 1
        sent += len(calls)
        wins += int(result["status"] == "recovered")
    assert checked == 16
    if not wins:
        async with sessions() as db:
            assert not await db.scalar(select(RecoveryCase.id).filter_by(**scope))
    print("MATRIX15", category, checked, wins, sent)
