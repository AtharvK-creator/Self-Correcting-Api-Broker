"""Run ONLY through run.sh. Synthetic upstream, actual broker routes and PostgreSQL."""
import asyncio, json, os, time, uuid, sys
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
import httpx
import uvicorn
from app.main import app
from app.auth.jwt import hash_password
from app.database import _get_session_factory
from app.models.application import Application, Environment
from app.models.users import User
from app.models.recovery import Policy, CorrectionCandidate
from app.models.events import FailureEvent
from app.broker.upstream import UpstreamResponse, UpstreamExecutionError
from app.evaluation.accelerated.inventory import inventory
from app.evaluation.accelerated.study import Service, key

services, calls, start, cases = {}, {}, {}, {}
dest = Path(sys.argv[1])


async def simulate(**kw):
    path = urlsplit(kw["url"]).path
    if path not in cases or kw["registered_host"]!="workshop.invalid":
        raise UpstreamExecutionError("Unknown fixture")
    cid = str(kw["correlation_id"])
    if cid not in services:
        services[cid] = Service(cases[path])
        calls[cid] = []
        start[cid] = time.monotonic()
    wire = dict(path=path,method=kw["method"],headers=kw["headers"],query=kw["query_params"],body=kw["body"])
    result = services[cid].send(wire,time.monotonic()-start[cid])
    calls[cid].append(dict(request=wire,response=result))
    if result["status"]=="timeout":
        raise UpstreamExecutionError("timed out")
    return UpstreamResponse(status_code=result["status"],body=result["body"],headers=result["headers"],
        latency_ms=int((time.monotonic()-start[cid])*1000) if len(calls[cid])==1 else 0,
        is_success=200<=result["status"]<300,correlation_id=cid)


async def run():
    url=make_url(os.environ["DATABASE_URL"])
    assert url.host=="127.0.0.1" and url.port!=5432 and url.database=="broker_test"
    assert os.environ["APP_ENV"]=="testing" and os.environ["LLM_ENABLED"]=="false"
    sessions=_get_session_factory()
    async with sessions.begin() as db:
        if await db.scalar(text("select token from calibration_sandbox"))!=os.environ["BENCH_MARKER"]:
            raise RuntimeError("Missing disposable cluster marker")
        env=Environment(application=Application(name="Workshop",slug="workshop"),name="Synthetic demo")
        db.add(env)
        await db.flush()
        scope=dict(application_id=env.application_id,environment_id=env.id)
        user=User(id=uuid.uuid4(),username="operator",email="operator@workshop.invalid",role="ADMIN",
                  hashed_password=hash_password(os.environ["DEMO_PASS"]),default_application_id=env.application_id,
                  default_environment_id=env.id)
        db.add(user)
        for action in ("parameter_rename","retry_after","normalize_field_type","contract_transform"):
            db.add(Policy(**scope,action_type=action,tier="AUTO_ELIGIBLE"))
    dataset={c["template"]:c for c in list(inventory())[:25]}
    names="tally station switch sequence bundle wrap coat measure single legacy conditional ambiguous denied capacity revision timeout throttle queued".split()
    for name in names:
        c=dataset[name]
        cases[c["original_request"]["path"]]=c
    spec=dict(openapi="3.0.3",info=dict(title="Workshop Dispatch",version="1.6"),
              servers=[dict(url="https://workshop.invalid")],
              paths={p:c["contract"]["paths"][p] for p,c in cases.items()})
    (dest/"workshop.json").write_text(json.dumps(spec,indent=2))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://lab/api/v1/") as client:
        token=await client.post("auth/token",data=dict(username="operator",password=os.environ["DEMO_PASS"]))
        token.raise_for_status()
        client.headers["Authorization"]="Bearer "+token.json()["access_token"]
        response=await client.post("integrations/import/openapi",files={"file":("workshop.json",json.dumps(spec))})
        response.raise_for_status()
        api=response.json()["apis"][0]["api_id"]
        reports=[]
        for name in names+["tally","wrap","station","tally"]:
            c=dataset[name]
            w=c["original_request"]
            cid=str(uuid.uuid4())
            data=dict(api_id=api,method="PUT",endpoint_path=w["path"],headers=w["headers"],
                      query_params=w["query"],body=w["body"])
            headers={"X-Correlation-ID":cid}
            t=time.perf_counter()
            resp=await client.post("broker/execute",json=data,headers=headers)
            ms=round((time.perf_counter()-t)*1000,2)
            resp.raise_for_status()
            result=resp.json()
            async with sessions() as db:
                failure=await db.scalar(select(FailureEvent.failure_class).filter_by(correlation_id=uuid.UUID(cid)))
                candidates=(await db.scalars(select(CorrectionCandidate).filter_by(correlation_id=uuid.UUID(cid)))).all()
                items=[dict(action=x.action_type,changes=x.changes,score=x.rank_score,confidence=x.confidence,
                            passed=x.safety_passed,selected=x.was_executed,history=bool(x.recovery_case_id),
                            verified_successes=x.source_detail.get("verified_successes")) for x in candidates]
            state=services[cid].state
            verified=bool(c["permitted"] and state==[key(c["permitted"])] and len(calls[cid])==2
                          and calls[cid][-1]["response"]["body"].get("effect")==state[0])
            assert len(state)<=1 and 1<=len(calls[cid])==result["attempt_count"]<=2
            assert result["status"]!="recovered" or verified
            row=dict(scenario=name,source="Synthetic service / live ASGI broker",trace=calls[cid],failure=failure,
                     candidates=items,status=result["status"],attempts=len(calls[cid]),ms=ms,
                     committed=len(state),verified=verified)
            if not reports:
                repeat=await client.post("broker/execute",json=data,headers=headers)
                assert repeat.status_code==409 and len(calls[cid])==2 and len(state)==1
                row["duplicate_correlation_status"]=repeat.status_code
            reports.append(row)
            print(name,result["status"],len(state),flush=True)
        (dest/"traces.json").write_text(json.dumps(reports,indent=2))
    print("Ready",flush=True)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=39811,log_level="warning"))
    async def stop():
        while not (dest/"STOP").exists():
            await asyncio.sleep(1)
        server.should_exit=True
    await asyncio.gather(server.serve(),stop())


if __name__=="__main__":
    with patch("app.api.v1.broker.execute_upstream",simulate), patch("app.recovery.orchestrator.execute_upstream",simulate):
        asyncio.run(run())
