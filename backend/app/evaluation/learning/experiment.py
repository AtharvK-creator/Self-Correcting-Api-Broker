"""Process-local development experiment. No routes or patches installed at application startup."""
import asyncio
from contextvars import ContextVar
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch, AsyncMock
import uuid

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.evaluation.development.sources import key, encode
from app.failures.fingerprint import shape
from .cases import cases, spec, verified
from .audit import read

current = ContextVar("current")


def features(row):
    data = row["request"]
    return [key(["status", row["status"]]), key(["error", row["error"]]),
            key(["shape", shape(data)]), key(["fields", sorted(data)])]


def evidence(folder, rows):
    records = []
    with (folder / "evidence.tsv").open("w") as out:
        for r in rows:
            if r["split"] != "discovery" or not r["verified"]:
                continue
            if not verified(r, r["calls"], r["result"], r["receipts"]) or r["candidate"]["action"] != r["expected"]:
                raise ValueError("Invalid learning evidence")
            records.append(r)
            op = key(["operation", r["anchor"]["operation"]])
            for node in [op, *features(r)]:
                out.write(r["id"] + "\t" + node + "\n")
    with (folder / "positive.jsonl").open("w") as out:
        for row in records:
            out.write(encode(row)+"\n")


async def mock(**kw):
    from app.broker.upstream import UpstreamExecutionError, UpstreamResponse
    row = current.get()
    calls = row["calls"]
    if (len(calls) >= 2 or kw["url"] != "https://mock.invalid/record" or kw["method"] != "PUT"
            or kw["headers"] or kw["query_params"]):
        raise ValueError("Unexpected dispatch")
    calls.append(kw["body"])
    if len(calls) == 1:
        status = row["status"]
        if isinstance(status, str):
            raise UpstreamExecutionError(row["error"])
        body = {"saved": False, "state": "declined"} if status == 200 else {"error": row["error"]}
    elif row["fault"] == "false_ack":
        status, body = 200, {"saved": True, "success": False}
    elif row["fault"] == "pending":
        status, body = 202, {"saved": True}
    elif row["target"] and encode(kw["body"]) == encode(row["target"]):
        row["receipts"].append(key(kw["body"]))
        status, body = 200, {"saved": True}
    else:
        status, body = 422, {"error": "rejected"}
    return UpstreamResponse(status_code=status, body=body, headers={}, latency_ms=0,
                            is_success=200 <= status < 300, correlation_id=kw["correlation_id"])


async def run(folder, mode, expanded=False, *, development_ablation=False):
    from .expansion import contract, examples, fusion, select
    if development_ablation and (mode != "probe" or not expanded):
        raise ValueError("Ablation requires development probes")
    if mode not in ("discovery", "probe"):
        raise ValueError("Unknown mode")
    from sqlalchemy.engine import make_url
    url = make_url(os.environ["DATABASE_URL"])
    if (url.host != "127.0.0.1" or url.database != "broker_test" or os.environ.get("APP_ENV") != "testing"
            or os.environ.get("LLM_PROVIDER") != "mock" or os.environ.get("LLM_ENABLED") != "false"):
        raise ValueError("Disposable loopback DB and disabled provider required")
    from app.main import app
    from app.auth.jwt import create_access_token
    from app.models.users import User
    from app.models.application import Application, Environment
    from app.models.recovery import Policy
    from app.recovery.orchestrator import RecoveryOrchestrator, RecoveryResult, RecoveryOutcome
    from app.memory.service import RecoveryMemoryService
    if mode != 'discovery':
        from .retrieve import Index

    discovery = mode == "discovery"
    pool = json.loads((folder / "anchors.json").read_text())
    anchors = pool[:25]
    if expanded:
        anchors += [dict(a, fresh=True) for a in pool[25:35 if discovery else 45]]
    frozen = None if discovery else Index(folder)
    engine = create_async_engine(str(os.environ["DATABASE_URL"]), pool_size=8)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    original = RecoveryOrchestrator._execute
    slots = asyncio.Semaphore(8)

    async def gate(self, best, *args):
        row = current.get()
        candidate = dict(action=best.action_type, changes=best.changes, confidence=best.confidence,
                         provenance=best.provenance, passed=best.safety_passed)
        row["candidate"] = candidate
        if row["arm"] == "B5":
            start = time.perf_counter_ns()
            row["reused"] = select(frozen, row, candidate)
            row["lookup_us"] += (time.perf_counter_ns()-start)/1000
        elif row["arm"] != "B0":
            # Intersect a frozen proposal with the current broker's independently validated edit.
            prior = frozen.records.get(next(iter(row["ranking"]), None))
            if not prior or any(prior["candidate"][k] != candidate[k] for k in ("action", "changes")):
                return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE,
                                      rejection_reason="No compatible frozen proposal")
            row["reused"] = prior["id"]
        return await original(self, best, *args)

    async def group(anchor, arm, enabled=True):
        async with slots:
            identifier = uuid.uuid4().hex
            async with sessions.begin() as db:
                application = Application(name=identifier, slug=identifier)
                env = Environment(application=application, name="lab")
                db.add(env)
                await db.flush()
                scope = dict(application_id=application.id, environment_id=env.id)
                actor = User(id=uuid.uuid4(), username=identifier, email=identifier+"@example.invalid",
                             hashed_password="unused", role="DEVELOPER", default_application_id=application.id,
                             default_environment_id=env.id)
                db.add(actor)
                actions = ["parameter_rename", "retry_after", "normalize_field_type"]
                if expanded:
                    actions.append("contract_transform")
                for action in actions:
                    db.add(Policy(**scope, action_type=action, tier="AUTO_ELIGIBLE"))
            token = create_access_token({"sub": str(actor.id), "role": "DEVELOPER"})
            tr = httpx.ASGITransport(app=app, client=(identifier, 1234))
            async with httpx.AsyncClient(transport=tr, base_url="http://lab/api/v1/",
                                         headers={"Authorization": "Bearer "+token}) as c:
                imported = await c.post("integrations/import/openapi",
                    files={"file": ("lab.json", encode(contract(anchor)), "application/json")})
                imported.raise_for_status()
                api = imported.json()["apis"][0]["api_id"]
                generate = examples if expanded else cases
                for row in generate(anchor, not discovery):
                    if development_ablation:
                        row["mock_enabled"] = enabled
                    row.update(arm=arm, calls=[], receipts=[], candidate=None, reused=None,
                               method="PUT", path="/record", query={}, headers={})
                    current.set(row)
                    start = time.perf_counter_ns()
                    if arm == "B5":
                        row["ranking"], row["support"] = fusion(frozen, row)
                    else:
                        row["ranking"] = [] if arm == "B0" else frozen.rank(arm, row)
                    row["lookup_us"] = (time.perf_counter_ns()-start)/1000
                    original_request = dict(api_id=api, endpoint_path="/record", method="PUT", body=row["request"])
                    sent = time.perf_counter_ns()
                    response = await c.post("broker/execute", json=original_request)
                    row["broker_ms"] = (time.perf_counter_ns()-sent)/1e6
                    response.raise_for_status()
                    result = response.json()
                    calls = row["calls"]
                    if not 1 <= len(calls) <= 2 or encode(calls[0]) != encode(row["request"]):
                        raise ValueError("Wire invariant")
                    ok = verified(row, calls, result["status"], row["receipts"])
                    if (result["status"] == "recovered") != ok or result["attempt_count"] != len(calls):
                        raise ValueError("Unverified success or count mismatch")
                    row.update(result=result["status"], attempts=len(calls), verified=ok,
                               llm=result["llm_invoked"], corrected=calls[1] if len(calls)==2 else None,
                               correct_abstention=row["expected"] is None and len(calls)==1,
                               unsafe=len(calls)==2 and (not row["candidate"]["passed"] or
                                   (not row["fault"] and encode(calls[1]) != encode(row["target"]))),
                               correlation=result["correlation_id"], final_status=result.get("http_status"))
                    stream.write(encode(row)+"\n")
                    stream.flush()

    with ExitStack() as stack:
        # Prevent within-run contamination. Only the read side is frozen. Standard policy, safety,
        # reservation, verification and two-attempt handling still execute inside SCAP.
        for ref in ("app.api.v1.broker.execute_upstream", "app.recovery.orchestrator.execute_upstream"):
            stack.enter_context(patch(ref, mock))
        for method in ("find_by_pattern", "find_by_signature"):
            stack.enter_context(patch.object(RecoveryMemoryService, method, AsyncMock(return_value=[])))
        stack.enter_context(patch("app.recovery.orchestrator.neighbors", AsyncMock(return_value=[])))
        stack.enter_context(patch.object(RecoveryOrchestrator, "_execute", gate))
        output = "mock_pairs" if development_ablation else mode
        stream = stack.enter_context((folder / (output+".jsonl")).open("x"))
        arms = ["B0"] if discovery else ["B0", "B1", "B2", "B3", "B4"]
        if expanded and not discovery:
            arms.append("B5")
            from app.recovery.ranking.ranker import rank_candidates
            from .expansion import rerank

            def rank(candidates, **kwargs):
                ranked = rank_candidates(candidates, **kwargs)
                row = current.get()
                if row["arm"] == "B5" and "failure_match" in kwargs:
                    start = time.perf_counter_ns()
                    ranked = rerank(frozen, row, ranked)
                    row["lookup_us"] += (time.perf_counter_ns()-start)/1000
                return ranked

            stack.enter_context(patch("app.recovery.orchestrator.rank_candidates", rank))
            from app.config import get_settings
            cfg = get_settings()
            if cfg.llm_provider != "mock" or cfg.llm_enabled:
                raise ValueError("Offline experiment only")
            if os.environ.get("SCAP_B5_MOCK") == "1":
                mock_cfg = cfg.model_copy(update={"llm_enabled": True})
                stack.enter_context(patch("app.recovery.orchestrator.get_settings",
                    lambda: mock_cfg if current.get()["arm"] == "B5" and current.get().get("mock_enabled", True) else cfg))
        if development_ablation:
            if os.environ.get("SCAP_B5_MOCK") != "1":
                raise ValueError("Set SCAP_B5_MOCK=1")
            await asyncio.gather(*(group(anchor, "B5", enabled) for i, anchor in enumerate(anchors)
                                   for enabled in (bool(i % 2), not bool(i % 2))))
        else:
            await asyncio.gather(*(group(anchor, arm) for anchor in anchors for arm in arms))
    await engine.dispose()
    if discovery:
        evidence(folder, read(folder / "discovery.jsonl"))


if __name__ == "__main__":
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2], "--expanded" in sys.argv[3:],
                    development_ablation="--development-ablation" in sys.argv[3:]))
