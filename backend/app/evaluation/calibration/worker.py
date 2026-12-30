"""Broker-side subprocess. Receives public requests via a local socket pair, never answer keys."""
import asyncio
from contextlib import ExitStack
from contextvars import ContextVar
import json
import os
from pathlib import Path
import socket
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch
import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url

current = ContextVar("trial")
blocked = ("graph_nodes","graph_edges","failure_patterns","embedding_records","recovery_cases")
host = "bench.invalid"


async def marked(db):
    marker = await db.scalar(text("SELECT token FROM calibration_sandbox"))
    if not marker or marker != os.environ.get("BENCH_MARKER"):
        raise ValueError("Unmarked cluster")


async def protect(db):
    await marked(db)
    await db.execute(text("""CREATE FUNCTION deny_learning() RETURNS trigger LANGUAGE plpgsql AS
        $$ BEGIN RAISE EXCEPTION 'sealed table'; END; $$"""))
    for table in blocked:
        await db.execute(text(f"""CREATE TRIGGER frozen BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE
                               ON {table} FOR EACH STATEMENT EXECUTE FUNCTION deny_learning()"""))
        try:
            async with db.begin_nested():
                await db.execute(text(f"DELETE FROM {table} WHERE FALSE"))
        except Exception as exc:
            if "sealed table" not in str(exc):
                raise
        else:
            raise RuntimeError("Write barrier missing")


async def snapshot(db):
    return {t:await db.scalar(text(f"SELECT count(*) FROM {t}")) for t in blocked}


def observation(db, request, scope, failure=None, **kw):
    # Keep real request and failure event FKs. Use a preallocated empty FK and a request-local fingerprint.
    from app.failures.patterns import record
    from app.failures.fingerprint import identity
    from app.models.events import FailureEvent
    if failure is None:
        return record(db, request, scope, **kw)
    kw["status"] = failure.http_status
    current.get().setdefault("failure_class", failure.failure_class)
    req = record(db, request, scope, **kw)
    req.is_success = False
    fp, path, keys, _ = identity(request, failure, scope)
    event = FailureEvent(**scope, failure_pattern_id=uuid.UUID(current.get()["fixture"]), request_event_id=req.id, correlation_id=request.correlation_id,
        failure_class=failure.failure_class, failure_signature=failure.failure_signature,
        http_status=failure.http_status, error_detail={"error_keys":keys},
        classifier_confidence=failure.classifier_confidence,is_recoverable=failure.is_recoverable)
    db.add(event)
    db.flush()
    pattern = SimpleNamespace(id=uuid.UUID(current.get()["fixture"]),fingerprint=fp,attributes={"path":path},graph_node_id=None)
    return SimpleNamespace(id=event.id,request_event_id=req.id,failure_pattern=pattern,error_detail=event.error_detail)


async def discard(*args, **kwargs):
    current.get()["suppressed"] += 1
    return SimpleNamespace(id=None, maturity="NOT_STORED")


async def no_neighbors(*args, **kwargs):
    return []


async def register(sessions, spec):
    from app.models.users import User
    from app.models.application import Application, Environment
    from app.models.registry import Api, ApiEndpoint, ApiVersion
    from app.models.recovery import Policy
    from app.registry.importers import parse
    from app.auth.jwt import create_access_token
    parsed = parse(json.dumps(spec).encode(), "openapi", "https://"+host)
    group, = parsed["apis"]
    op, = group["operations"]
    uid = uuid.uuid4().hex
    async with sessions.begin() as db:
        env = Environment(application=Application(name=uid, slug=uid), name="isolated")
        db.add(env)
        await db.flush()
        scope = dict(application_id=env.application_id, environment_id=env.id)
        actor = User(id=uuid.uuid4(), username=uid, email=uid+"@example.invalid",
                     hashed_password="unused", role="DEVELOPER", default_application_id=env.application_id,
                     default_environment_id=env.id)
        db.add(actor)
        for action in ("parameter_rename","retry_after","normalize_field_type","contract_transform"):
            db.add(Policy(**scope,action_type=action,tier="AUTO_ELIGIBLE"))
        api = Api(**scope,id=uuid.uuid4(),name=group["name"],base_url=group["base_url"],registered_host=host)
        ep = ApiEndpoint(api=api,path=op["path"],method=op["method"],match_path=op["path"],
                         description=op["title"],is_idempotent=False)
        db.add_all([api,ep,ApiVersion(endpoint=ep,version_string=parsed["version"],
                                     schema_snapshot={**op["schema"],"parameters":op["parameters"]})])
        # A fixed, evidence-free FK placeholder satisfies migration 0003.
        from app.failures.patterns import node
        from app.models.events import FailurePattern
        await db.flush()
        def placeholder(session):
            return node(session, scope, "FAILURE_PATTERN", uid, "EMPTY", {})
        fixture = uuid.uuid4()
        db.add(FailurePattern(**scope,id=fixture,graph_node_id=await db.run_sync(placeholder),
                              fingerprint=uid, failure_class="EMPTY"))
    return fixture,str(api.id),create_access_token({"sub":str(actor.id),"role":"DEVELOPER"}),uid


async def run(channel, model, experiment=None):
    url = make_url(os.environ["DATABASE_URL"])
    if (url.host!="127.0.0.1" or url.database!="broker_test" or not url.port or url.port==5432
            or os.environ["APP_ENV"]!="testing" or os.environ["LLM_PROVIDER"]!="mock"
            or os.environ["LLM_ENABLED"]!="false"):
        raise ValueError("Require disposable local cluster and disabled external providers")

    def network_guard(event,args):
        if event=="socket.connect" and args[1]!=("127.0.0.1",url.port):
            raise RuntimeError("External connection blocked")
    sys.addaudithook(network_guard)
    from app.main import app
    from app.database import _get_session_factory, _get_engine
    from app.config import get_settings
    from app.broker.upstream import UpstreamExecutionError, UpstreamResponse
    from app.recovery.orchestrator import RecoveryOrchestrator, RecoveryResult, RecoveryOutcome
    from app.memory.service import RecoveryMemoryService
    from app.recovery.ranking.ranker import rank_candidates
    from app.recovery.deterministic.confidence_gate import evaluate_confidence
    from app.recovery.llm.providers import MockLLMProvider
    from ..learning.retrieve import Index
    from ..learning.expansion import fusion, select, rerank
    from ..development.sources import key
    sessions = _get_session_factory()
    cfg = get_settings()
    if cfg.llm_provider!="mock" or cfg.llm_enabled or make_url(cfg.database_url)!=url:
        raise ValueError("Unexpected settings")
    async with sessions.begin() as db:
        await marked(db)
    jobs = json.loads(channel.readline())
    fixtures = {}
    slots = asyncio.Semaphore(10)

    async def prepare(i, arm, spec, request, mock):
        async with slots:
            fixtures[i] = await register(sessions,spec)

    await asyncio.gather(*(prepare(*job) for job in jobs))
    async with sessions.begin() as db:
        await protect(db)
        before = await snapshot(db)
    frozen = Index(model)
    if experiment is not None:
        frozen = experiment(frozen)
    mock_cfg = cfg.model_copy(update={"llm_enabled":True,"skip_redundant_mock":True})
    execute = RecoveryOrchestrator._execute
    pipeline = RecoveryOrchestrator._pipeline

    async def diagnose(self, *args, **kwargs):
        try:
            return await pipeline(self, *args, **kwargs)
        except Exception as error:
            import traceback
            # Record code locations only, without request values or exception messages.
            print(type(error).__name__, [(Path(f.filename).name,f.lineno)
                                         for f in traceback.extract_tb(error.__traceback__)],file=sys.stderr)
            raise
    async def count_mock(self, **kw):
        from .provider import fixture
        current.get()["invocations"] += 1
        sent = current.get()["calls"][0]
        result = fixture("generate",{k:list(sent[k] or {}) for k in ("query","body")},kw["api_schema"])
        current.get()["mock_candidates"] = len(result.candidates)
        return result

    def confidence(candidates, **kw):
        result = evaluate_confidence(candidates, **kw)
        current.get()["gates"].append(dict(score=result.score,sufficient=result.sufficient,
                                           evidence=result.evidence_count))
        return result

    async def transport(**kw):
        r = current.get()
        if kw["url"] != "https://"+host+r["path"] or kw["registered_host"] != host or len(r["calls"])>=2:
            raise RuntimeError("Dispatch outside fixture")
        sent = dict(method=kw["method"],path=r["path"],query=kw["query_params"],body=kw["body"],headers=kw["headers"])
        r["calls"].append(sent)
        channel.write((json.dumps([r["index"],sent])+"\n").encode())
        answer = json.loads(channel.readline())
        code = answer["status"]
        if len(r["calls"]) == 1:
            r.update(status=code,error=answer["body"]["code"])
            start = time.perf_counter_ns()
            if experiment is not None and r["arm"]!="B0":
                r["ranking"],r["support"] = frozen.lookup(r)
            elif r["arm"]=="B5":
                r["ranking"], r["support"] = fusion(frozen,r)
            elif r["arm"]!="B0":
                r["ranking"] = frozen.rank(r["arm"],r)
            r["lookup_us"] = (time.perf_counter_ns()-start)/1000
        if isinstance(code,str):
            raise UpstreamExecutionError("timed out" if code=="timeout" else "connection lost")
        return UpstreamResponse(status_code=code,body=answer["body"],headers=answer["headers"],
             latency_ms=0,is_success=200<=code<300,correlation_id=kw["correlation_id"])

    def rank(candidates,**kw):
        ranked = rank_candidates(candidates,**kw)
        r = current.get()
        if r["arm"]=="B5" and "failure_match" in kw:
            return rerank(frozen,r,ranked)
        return ranked

    async def gate(self,best,*args):
        r = current.get()
        proposal = dict(action=best.action_type,changes=best.changes,confidence=best.confidence,
            provenance=best.provenance,passed=best.safety_passed,signals=best.source_detail["signals"],
            rank_score=best.rank_score)
        r["candidate"] = proposal
        if not best.safety_passed or best.policy_tier!="AUTO_ELIGIBLE":
            raise RuntimeError("Unsafe dispatch")
        # Capture the finalist before retrieval veto or dispatch, independent of receipts.
        if best.action_type == "contract_transform":
            from app.broker.transforms import proposal as transform
            edits, wire = transform(self._contract, self._wire)
            if edits != best.changes:
                raise ValueError("Recipe drift")
        else:
            wire = self._wire.changed(best.action_type,best.changes)
        r["proposed_wire"] = dict(r["calls"][0],body=wire.body,query=wire.query_params,headers=wire.headers)
        if r["arm"]=="B5":
            r["reused"] = select(frozen,r,proposal)
        elif r["arm"]!="B0":
            item = next(iter(r["ranking"]),None)
            if not item or any(frozen.records[item]["candidate"][k]!=proposal[k] for k in ("action","changes")):
                return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE,rejection_reason="No matching history")
            r["reused"] = item
        return await execute(self,best,*args)

    async def one(index, arm, spec, request, mock):
        async with slots:
            fixture, api, token, uid = fixtures.pop(index)
            op = key([spec["info"],request["method"],request["path"]])
            if op in frozen.operations:
                raise ValueError("Unexpected endpoint collision")
            r = dict(fixture=str(fixture),index=index,arm=arm,path=request["path"],anchor={"operation":op},request=request["body"],
                     ranking=[],candidate=None,calls=[],suppressed=0,invocations=0,reused=None,mock=mock,gates=[])
            current.set(r)
            payload = dict(api_id=api,method=request["method"],endpoint_path=request["path"],
                           query_params=request["query"],body=request["body"],headers=request["headers"])
            tr = httpx.ASGITransport(app=app,client=(uid,1234))
            async with httpx.AsyncClient(transport=tr,base_url="http://lab/api/v1/",
                                         headers={"Authorization":"Bearer "+token}) as client:
                start = time.perf_counter()
                response = await client.post("broker/execute",json=payload)
                r["ms"] = 1000*(time.perf_counter()-start)
                response.raise_for_status()
                result = response.json()
                if (result["attempt_count"] != len(r["calls"]) or r["calls"][0] != request
                        or bool(r["invocations"]) != result["llm_invoked"]):
                    raise ValueError("Trace mismatch")
                r["result"] = result["status"]
                channel.write((json.dumps(["result",r])+"\n").encode())

    with ExitStack() as stack:
        if experiment is not None:
            frozen.install(stack,current)
        for module in ("app.api.v1.broker","app.recovery.orchestrator"):
            stack.enter_context(patch(module+".record",observation))
            stack.enter_context(patch(module+".execute_upstream",transport))
        for name,func in dict(neighbors=no_neighbors,link_case=lambda *args:None,
                              rank_candidates=rank,evaluate_confidence=confidence,
                              get_settings=lambda:mock_cfg if current.get()["mock"] else cfg).items():
            stack.enter_context(patch("app.recovery.orchestrator."+name,func))
        for name in ("create_from_llm_success","create_from_deterministic"):
            stack.enter_context(patch.object(RecoveryMemoryService,name,discard))
        stack.enter_context(patch.object(MockLLMProvider,"generate_candidates",count_mock))
        stack.enter_context(patch.object(RecoveryOrchestrator,"_execute",gate))
        stack.enter_context(patch.object(RecoveryOrchestrator,"_pipeline",diagnose))
        await asyncio.gather(*(one(*job) for job in jobs))
    async with sessions.begin() as db:
        after = await snapshot(db)
        errors = await db.scalar(text("SELECT count(*) FROM audit_events WHERE event_type='PIPELINE_ERROR'"))
        if before!=after or errors:
            raise RuntimeError(f"Unexpected mutation or pipeline errors {errors}")
    await _get_engine().dispose()
    channel.write((json.dumps(["done",dict(before=before,after=after,blocked=len(blocked),errors=errors)])+"\n").encode())


if __name__=="__main__":
    with socket.socket(fileno=int(sys.argv[1])) as sock:
        stream = SimpleNamespace(write=sock.sendall,readline=sock.makefile("rb").readline)
        asyncio.run(run(stream,Path(sys.argv[2])))
