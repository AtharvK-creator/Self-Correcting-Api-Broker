"""Exercise the scoped broker and real database with controlled network boundaries."""
import uuid

import pytest
from sqlalchemy import text

from app.broker.upstream import UpstreamExecutionError, UpstreamResponse
from app.config import get_settings
from app.models.recovery import Policy
from app.recovery.llm.base import LLMInvocationResult
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes

SPEC = b"""
openapi: 3.1.0
info: {title: Orders, version: '1'}
servers: [{url: https://orders.example.org}]
paths:
  /orders/{id}:
    put:
      parameters: [{name: id, in: path, required: true, schema: {type: integer}}]
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/Order'}
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                type: object
                required: [saved]
                properties: {saved: {type: boolean}}
components:
  schemas:
    Order:
      type: object
      additionalProperties: false
      required: [account_id]
      properties:
        account_id: {type: integer, minimum: 1}
        profile: {type: object}
"""


@pytest.mark.parametrize("outcome", ["verified", "business_failure", "response_schema_mismatch",
                                     "pending", "transport_failure", "invalid_request", "original_unverified"])
async def test_contract_recovery(sessions, client, scopes, monkeypatch, outcome):
    own = scopes[0]
    user = account(own, "DEVELOPER")
    async with sessions.begin() as db:
        db.add_all([user, Policy(**own, action_type="parameter_rename", tier="AUTO_ELIGIBLE")])
    client.headers.update(headers(user))
    result = await client.post("integrations/import/openapi", files={"file": ("orders.yaml", SPEC)})
    assert result.status_code == 200, result.text
    payload = dict(api_id=result.json()["apis"][0]["api_id"], endpoint_path="/orders/42", method="PUT",
                   headers={"Authorization": "Bearer CANARY-header"}, query_params={"api_key": "CANARY-query"},
                   body={"accountId": 0 if outcome == "invalid_request" else 77,
                         "profile": {"password": "CANARY-password"}})
    calls, prompts = [], []

    class Provider:
        async def generate_candidates(self, **kw):
            prompts.append(kw)
            return LLMInvocationResult([], 0, 0, 0, True)

    async def upstream(**kw):
        calls.append(kw)
        status, body = 400, {"error": "unknown field"}
        if outcome == "original_unverified":
            status, body = 200, {"saved": True, "ok": False}
        elif "accountId" not in kw["body"]:
            if outcome == "transport_failure":
                raise UpstreamExecutionError("unavailable")
            status = 202 if outcome == "pending" else 200
            body = {"saved": "yes"} if outcome == "response_schema_mismatch" else {"saved": True}
            if outcome == "business_failure":
                body["success"] = False
        return UpstreamResponse(status_code=status, body=body, headers={}, latency_ms=1,
                                is_success=status < 300, correlation_id=kw["correlation_id"])

    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider", Provider)
    for i in range(3 if outcome == "verified" else 1):
        monkeypatch.setattr(get_settings(), "llm_enabled", i != 1)
        corr = str(uuid.uuid4())
        result = await client.post("broker/execute", headers={"X-Correlation-ID": corr}, json=payload)
        assert result.status_code == 200, result.text
        trace = (await client.get("graph/executions/" + corr)).json()
        assert "CANARY" not in str(trace)
        if outcome == "original_unverified":
            assert len(calls) == 1 and not prompts and result.json()["status"] == "failure"
            assert trace["requests"][0]["verification"] == "business_failure"
        elif outcome == "invalid_request":
            assert len(calls) == 1 and result.json()["status"] != "recovered"
        else:
            assert trace["requests"][-1]["verification"] == outcome, trace
            assert calls[-1]["body"] == {"account_id": 77, "profile": payload["body"]["profile"]}
            assert calls[-2]["body"] == payload["body"]
            expected = {"verified": "recovered", "pending": "accepted"}.get(outcome, "recovery_failed")
            assert result.json()["status"] == expected
    for call in calls:
        assert call["headers"] == payload["headers"] and call["query_params"] == payload["query_params"]
        assert call["body"]["profile"]["password"] == "CANARY-password"
    if outcome == "verified":
        assert len(prompts) == 1 and "CANARY" not in str(prompts)
        assert prompts[0]["api_schema"]["body"]["account_id"]["required"]
        assert trace["attempt"]["deterministic"] and not trace["attempt"]["llm"]
        selected, = [c for c in trace["candidates"] if c["selected"]]
        assert selected["signals"]["historical_success"] == 1
    async with sessions() as db:
        for table in ("request_events", "recovery_cases", "correction_candidates", "recovery_attempts",
                      "model_runs", "audit_events", "graph_nodes"):
            rows = (await db.scalars(text(f"SELECT to_jsonb(t)::text FROM {table} t WHERE application_id=:a"),
                                     {"a": own["application_id"]})).all()
            assert "CANARY" not in str(rows), table
            if table == "recovery_cases":
                assert len(rows) == int(outcome == "verified")
