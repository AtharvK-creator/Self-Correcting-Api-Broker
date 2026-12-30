"""Dashboard contracts on the disposable PostgreSQL stack."""
import uuid

from app.broker.upstream import UpstreamResponse
from app.failures.patterns import record
from app.models.recovery import Policy
from app.models.registry import Api
from tests_integration.test_patterns import pytestmark, sample, sessions
from tests_integration.test_phase3 import account, client, headers, scopes


async def test_trace_and_evidence(client, sessions, scopes, monkeypatch):
    own, staging, other = scopes
    users = [account(s, "DEVELOPER") for s in scopes]
    async with sessions.begin() as db:
        db.add_all(users)
        db.add(Policy(**own, action_type="parameter_rename", tier="AUTO_ELIGIBLE"))
    calls = []

    async def upstream(**kw):
        calls.append(kw["url"])
        ok = len(calls) == 2
        return UpstreamResponse(status_code=200 if ok else 400, headers={}, latency_ms=len(calls)*10,
                                body={"saved": True} if ok else {"error": "unknown field", "token": "hidden"},
                                is_success=ok, correlation_id=kw["correlation_id"])

    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    assert (await client.get("graph/executions")).status_code == 401
    client.headers.update(headers(users[0]))
    result = await client.post("apis", json=dict(name="orders", registered_host="example.org",
                                                base_url="https://example.org"))
    payload = dict(api_id=result.json()["id"], endpoint_path="/orders/1", body={"customerId":123})
    result = await client.post("broker/execute", json=payload)
    corr = result.json()["correlation_id"]
    path = "graph/executions/" + corr
    detail = (await client.get(path)).json()
    assert detail["broker_mode"] == "auto"
    assert [r["latency"] for r in detail["requests"]] == [10, 20]
    assert detail["attempt"]["outcome"] == "SUCCESS"
    selected = next(c for c in detail["candidates"] if c["selected"])
    assert selected["executed"] and selected["safety"] and "changes" not in selected
    assert "hidden" not in str(detail)
    assert "MEMORY_MISS" in [a["event"] for a in detail["audit"]]
    for q in [corr, "orders", selected["action"], detail["requests"][0]["pattern"]]:
        rows = (await client.get("graph/executions", params=dict(q=q, corrections=True, hours=24))).json()
        assert len(rows["items"]) == 1 and rows["items"][0]["correlation_id"] == corr
    node = rows["items"][0]["graph_node_id"]
    info = (await client.get("graph/inspect/" + node)).json()
    assert sum(day["count"] for day in info["days"]) == 1 and len(info["days"]) == 7
    assert info["recent"][0]["correlation_id"] == corr
    assert info["cases"][0]["id"] == detail["attempt"]["case"]
    graph = (await client.get(f"graph/neighborhood/{node}?include_evidence=true")).json()
    assert graph["edges"][0]["verification"] == "OBSERVED"
    assert graph["edges"][0]["origin"] == "broker"
    assert "hidden" not in str(graph) + str(info)
    metrics = (await client.get("graph/overview")).json()
    assert metrics["mean_recovery_ms"] >= 0 and metrics["new_patterns"] == 1
    assert (await client.get(path, params=other)).status_code == 404
    for user in users[1:]:
        client.headers.update(headers(user))
        assert (await client.get(path)).status_code == 404
        assert (await client.get("graph/inspect/" + node)).status_code == 404
        assert not (await client.get("graph/executions")).json()["items"]


async def test_history_pages_and_filters(client, sessions, scopes):
    own = scopes[0]
    user = account(own, "VIEWER")
    async with sessions.begin() as db:
        api = Api(**own, name="orders", registered_host="example.org", base_url="https://example.org")
        db.add_all([api, user])
        await db.flush()
        for i in range(21):
            req, failure = sample(api.id)
            await db.run_sync(record, req, own, failure, broker_mode="disabled")
    client.headers.update(headers(user))
    path = "graph/executions"
    first = (await client.get(path)).json()
    second = (await client.get(path, params={"offset": 20})).json()
    assert first["more"] and len(first["items"]) == 20 and len(second["items"]) == 1
    assert second["items"][0] not in first["items"] and not second["more"]
    for params in [dict(confidence=.5), dict(corrections=True), dict(failure_class="other"), dict(q="%")]:
        assert not (await client.get(path, params=params)).json()["items"]
    for params in [dict(confidence=2), dict(offset=-1), dict(hours=-1)]:
        assert (await client.get(path, params=params)).status_code == 422
    assert (await client.get(f"{path}/{uuid.uuid4()}")).status_code == 404
    trace = (await client.get(f"{path}/{req.correlation_id}")).json()
    assert trace["broker_mode"] == "disabled" and trace["attempt"] is None
    assert "hidden" not in str(trace)
    for node in (await client.get("graph/search")).json():
        info = (await client.get("graph/inspect/" + node["id"])).json()
        assert sum(day["count"] for day in info["days"]) == 21
        assert len(info["recent"]) == 8



async def test_policy_evidence_and_approval(client, sessions, scopes):
    from app.models.recovery import ApprovalRequest, AuditEvent, CorrectionCandidate, RecoveryAttempt

    own = scopes[0]
    user = account(own, "VIEWER")
    async with sessions.begin() as db:
        api = Api(**own, name="protected", registered_host="example.org", base_url="https://example.org")
        db.add_all([api, user])
        await db.flush()
        req, failure = sample(api.id)
        event = await db.run_sync(record, req, own, failure)
        identifiers = dict(**own, correlation_id=req.correlation_id)
        blocked = CorrectionCandidate(**identifiers, action_type="retry", provenance="DETERMINISTIC",
            safety_passed=False, was_rejected=True, rejection_reason="hidden",
            safety_detail={"checks":[{"check":"idempotency", "passed":False, "detail":"hidden"}]},
            changes=[{"value":"hidden"}])
        manual = CorrectionCandidate(**identifiers, action_type="parameter_rename", provenance="LLM",
            policy_tier="APPROVAL_REQUIRED", safety_passed=True, confidence=.9)
        db.add_all([blocked, manual, RecoveryAttempt(**identifiers, outcome="TERMINAL_FAILURE",
            original_request_event_id=event.request_event_id, failure_event_id=event.id)])
        await db.flush()
        db.add_all([ApprovalRequest(**identifiers, candidate_id=manual.id, justification="hidden"),
                    AuditEvent(**identifiers, candidate_id=manual.id, event_type="APPROVAL_REQUIRED"),
                    AuditEvent(**identifiers, candidate_id=blocked.id, event_type="CANDIDATE_REJECTED")])
    client.headers.update(headers(user))
    detail = (await client.get(f"graph/executions/{req.correlation_id}")).json()
    assert "hidden" not in str(detail) and detail["broker_mode"] is None
    proposals = {c["action"]: c for c in detail["candidates"]}
    assert proposals["retry"]["blocked"] == ["idempotency"]
    assert proposals["parameter_rename"]["approval"] == "PENDING"
    assert not any(c["selected"] for c in proposals.values())
    metrics = (await client.get("graph/overview")).json()
    assert metrics["blocked"] == metrics["approval_required"] == metrics["failed"] == 1
    assert len((await client.get("graph/executions?confidence=.8")).json()["items"]) == 1
