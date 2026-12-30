import pytest
from app.evaluation.calibration.provider import fixture
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import client, scopes
from tests_integration.test_phase13 import install, response, transport


@pytest.mark.parametrize("mode",["malformed","abstain","outage"])
async def test_provider_fallback(client,sessions,scopes,monkeypatch,mode):
    api = await install(client,sessions,scopes[0])
    calls = []
    class Provider:
        async def generate_candidates(self,**kwargs):
            return fixture(mode,{},kwargs["api_schema"])
    monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider",Provider)
    async def upstream(**kw):
        calls.append(kw["body"])
        if len(calls)==1:
            return response(kw,400,{"error":"unknown field"})
        return response(kw,200,{"saved":True})
    transport(monkeypatch,upstream)
    result = (await client.post("broker/execute",json=dict(api_id=api,endpoint_path="/orders/18",
                method="PUT",body={"accountId":18}))).json()
    assert result["llm_invoked"] and result["status"]=="recovered"
    assert calls==[{"accountId":18},{"account_id":18}]


async def test_rejected_retry_reports_model(client,sessions,scopes,monkeypatch):
    from fastapi import HTTPException
    from app.broker import resilience
    api = await install(client,sessions,scopes[0])
    original = resilience.admission
    calls = []
    async def deny(*args,**kwargs):
        if kwargs.get("retry"):
            raise HTTPException(429,"capacity")
        return await original(*args,**kwargs)
    async def upstream(**kw):
        calls.append(kw["body"])
        return response(kw,400,{"error":"unknown field"})
    monkeypatch.setattr(resilience,"admission",deny)
    transport(monkeypatch,upstream)
    result = (await client.post("broker/execute",json=dict(api_id=api,endpoint_path="/orders/24",
                method="PUT",body={"accountId":24}))).json()
    assert result["status"]=="recovery_failed" and len(calls)==1 and result["llm_invoked"]


@pytest.mark.parametrize("action",["move","unit_default","convert_unit","enum_alias"])
async def test_declared_end_to_end(client,sessions,scopes,monkeypatch,action):
    import json
    from app.config import get_settings
    from app.models.recovery import Policy
    from tests_integration.test_phase3 import account, headers
    actor = account(scopes[0],"DEVELOPER")
    async with sessions.begin() as db:
        db.add_all([actor,Policy(**scopes[0],action_type="contract_transform",tier="AUTO_ELIGIBLE")])
    client.headers.update(headers(actor))
    cfg = get_settings()
    monkeypatch.setattr(cfg,"public_repair_symbols",("woven",))
    monkeypatch.setattr(cfg,"skip_redundant_mock",True)
    expected = dict(depth=20,unit="mm",texture="woven")
    body = dict(expected)
    rule = dict(op=action,path=["depth"])
    if action=="move":
        body["pack"]={"size":body.pop("depth")}
        rule["from"]=["pack","size"]
    elif action=="enum_alias":
        rule.update({"path":["texture"],"from":"knit","to":"woven"})
        body["texture"]="knit"
    else:
        rule["unit"]="mm"
        if action=="unit_default":
            del body["unit"]
        else:
            body.update(depth=2,unit="cm")
    shape = dict(type="object",additionalProperties=False,required=list(expected),properties={
        "depth":{"type":"integer","minimum":1,"maximum":32},"unit":{"type":"string","enum":["mm"]},
        "texture":{"type":"string","enum":["woven","plain"]}})
    op = {"x-scap-repair":rule,"x-state":{"metric":"depth","unit":"mm"},
          "requestBody":{"required":True,"content":{"application/json":{"schema":shape}}},
          "responses":{"200":{"description":"ok"}}}
    doc = {"openapi":"3.0.3","info":{"title":"Sample","version":"9"},
           "servers":[{"url":"https://sample.example.org"}],"paths":{"/parts":{"put":op}}}
    upload = await client.post("integrations/import/openapi",files={"file":("parts.json",json.dumps(doc).encode())})
    api = upload.json()["apis"][0]["api_id"]
    calls = []
    async def upstream(**kw):
        calls.append(kw["body"])
        if kw["body"]==expected:
            return response(kw,200,{"saved":True})
        return response(kw,422,{"error":"invalid input"})
    transport(monkeypatch,upstream)
    r = (await client.post("broker/execute",json=dict(api_id=api,method="PUT",endpoint_path="/parts",body=body))).json()
    assert r["status"]=="recovered" and not r["llm_invoked"] and calls==[body,expected]
