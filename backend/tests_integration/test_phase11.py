import uuid

from app.broker.upstream import UpstreamResponse
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase8 import SPEC


async def test_operator_workflow(sessions, client, scopes, monkeypatch):
    own, _, other = scopes
    admin, dev, foreign = account(own), account(own, "DEVELOPER"), account(other)
    async with sessions.begin() as db:
        db.add_all([admin, dev, foreign])
    policy = dict(action_type="parameter_rename", tier="AUTO_ELIGIBLE")
    client.headers.update(headers(dev))
    assert (await client.post("policies", json=policy)).status_code == 403
    client.headers.update(headers(admin))
    assert (await client.post("policies", json=dict(policy, action_type="host_change"))).status_code == 422
    created = await client.post("policies", json=policy)
    path = "policies/" + created.json()["id"]
    assert (await client.delete(path)).status_code == 204
    assert (await client.post("policies", json=policy)).status_code == 409
    assert (await client.patch(path, json={"is_active": True})).json()["is_active"]
    events = (await client.get("audit?event_type=POLICY_UPDATED")).json()
    assert events[0]["actor_id"] == str(admin.id)
    result = await client.post("integrations/import/openapi", files={"file": ("orders.yaml", SPEC)})
    api = result.json()["apis"][0]["api_id"]
    catalog = f"apis/{api}/endpoints"
    assert (await client.get(catalog)).json()["items"][0]["path"] == "/orders/{id}"
    assert (await client.get(catalog + "?offset=50")).json()["items"] == []

    async def upstream(**kw):
        ok = "account_id" in kw["body"]
        return UpstreamResponse(status_code=200 if ok else 400, headers={}, latency_ms=1,
                                body={"saved": True} if ok else {"error": "unknown field"},
                                is_success=ok, correlation_id=kw["correlation_id"])

    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)
    corr = str(uuid.uuid4())
    result = await client.post("broker/execute", headers={"X-Correlation-ID": corr},
                               json=dict(api_id=api, endpoint_path="/orders/42", method="PUT",
                                         body={"accountId": 77}))
    assert result.json()["status"] == "recovered", result.text
    counts = (await client.get("analytics/operations")).json()
    assert counts["originals"] == counts["deterministic"] == counts["first_failed"] == 1
    assert counts["dispatches"] == 2 and counts["reviews"] == 0
    trace = (await client.get("graph/executions/" + corr)).json()
    assert trace["requests"][0]["id"] and trace["candidates"][0]["edits"][0]["target"] == "account_id"
    assert trace["requests"][0]["node"] and counts["unsafe"] == counts["rejected"] == 0
    request_id = trace["requests"][0]["id"]
    assert (await client.get("requests/" + request_id)).json()["correlation_id"] == corr
    assert (await client.get("recovery/" + trace["attempt"]["id"])).json()["correlation_id"] == corr
    assert (await client.patch("apis/" + api, json={"is_active": False})).status_code == 200
    assert (await client.get("apis")).json() == []
    assert (await client.get("apis?include_inactive=true")).json()[0]["id"] == api
    trail = (await client.get("audit?correlation_id=" + corr)).json()
    assert trail and all(row["correlation_id"] == corr for row in trail)
    settings = (await client.get("settings")).json()
    assert settings["embeddings"] is not None and "secret_key" not in settings
    assert (await client.get("evaluation/runs")).json() == []
    run = await client.post("evaluation/runs", json=dict(name="Phase 11", baseline="P1", scenario_set="scenario_lab_v1"))
    assert (await client.post("evaluation/runs/" + run.json()["id"] + "/execute")).status_code == 200
    results = (await client.get("evaluation/runs")).json()[0]["results"]
    assert results["mode"] == "offline_simulation" and "scenarios" not in results
    assert results["summary"]["upstream_calls"] == 0
    client.headers.update(headers(foreign))
    assert (await client.get("evaluation/runs")).json() == []
    assert (await client.get(catalog)).status_code == 404
    assert (await client.get("analytics/operations")).json()["originals"] == 0
    assert (await client.get("audit?event_type=POLICY_UPDATED")).json() == []
    assert (await client.patch(path, json={"is_active": False})).status_code == 404
