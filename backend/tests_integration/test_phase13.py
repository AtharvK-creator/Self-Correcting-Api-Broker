"""Closed-loop pilot rehearsal. Only the upstream transport is simulated."""
import asyncio
from collections import Counter
import json
import math
import os
from statistics import mean
import time
import uuid

import pytest

from app.broker.upstream import UpstreamExecutionError, UpstreamResponse
from app.models.recovery import Policy
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes
from tests_integration.test_phase8 import SPEC


def latency(values):
    ordered = sorted(values)
    return {**{f"p{p}": round(ordered[math.ceil(len(values)*p/100)-1], 2) for p in [50, 95, 99]},
            "mean": round(mean(values), 2), "max": round(max(values), 2)}


async def install(client, sessions, scope, *, integer_policy=False):
    user = account(scope, "DEVELOPER")
    async with sessions.begin() as db:
        db.add(user)
        if integer_policy:
            db.add(Policy(**scope, action_type="normalize_field_type", tier="AUTO_ELIGIBLE"))
        for action in ("parameter_rename", "retry_after"):
            db.add(Policy(**scope, action_type=action, tier="AUTO_ELIGIBLE"))
    client.headers.update(headers(user))
    result = await client.post("integrations/import/openapi", files={"file": ("orders.yaml", SPEC)})
    assert result.status_code == 200, result.text
    return result.json()["apis"][0]["api_id"]


def response(kw, status, body):
    return UpstreamResponse(status_code=status, body=body, headers={}, latency_ms=1,
                            is_success=200 <= status < 300, correlation_id=kw["correlation_id"])


def transport(monkeypatch, upstream):
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", upstream)
    monkeypatch.setattr("app.recovery.orchestrator.execute_upstream", upstream)


async def send(client, api, body, number, corr):
    start = time.perf_counter()
    result = await client.post("broker/execute", headers={"X-Correlation-ID": str(corr)}, json={
        "api_id": api, "method": "PUT", "endpoint_path": f"/orders/{number}",
        "body": body, "headers": {"X-Request-Tag": "pilot"}, "query_params": {"region": "eu"}})
    elapsed = (time.perf_counter()-start)*1000
    assert result.status_code == 200, (number, result.status_code)
    return result.json(), elapsed


async def pace_burst(previous, *, monotonic=time.perf_counter, wall=time.time,
                     sleep=asyncio.sleep):
    """Space burst starts by two seconds on both the deadline and quota clocks."""
    while True:
        now = monotonic(), wall()
        if previous is None:
            return now
        wait = max(previous[0] + 2 - now[0], previous[1] + 2 - now[1])
        if wait <= 0:
            return now
        # A host clock correction can occur during sleep. Never send a catch-up burst.
        await sleep(wait)


async def test_burst_clock_discontinuity():
    clocks = [10.0, 100.0]
    sleeps = []

    async def advance(delay):
        sleeps.append(delay)
        clocks[0] += delay
        clocks[1] += delay
        if len(sleeps) == 1:
            clocks[1] -= 1.5

    async def tick(previous):
        return await pace_burst(previous, monotonic=lambda: clocks[0],
                                wall=lambda: clocks[1], sleep=advance)

    first = await tick(None)
    assert first == (10, 100)
    second = await tick(first)
    assert second == (13.5, 102)
    clocks[1] += 10
    assert await tick(second) == (15.5, 114)
    assert sleeps == [2, 1.5, 2]


@pytest.mark.skipif(os.environ.get("SCAP_SOAK") != "1", reason="Explicit two-minute pilot workload")
async def test_sustained(client, sessions, scopes, monkeypatch):
    api = await install(client, sessions, scopes[0])
    calls, committed = Counter(), {}
    timings = {"normal": [], "recovered": []}

    async def upstream(**kw):
        key = kw["correlation_id"]
        calls[key] += 1
        await asyncio.sleep(.01)
        if "accountId" in kw["body"]:
            return response(kw, 400, {"error": "unknown field"})
        assert key not in committed
        committed[key] = kw["body"]
        return response(kw, 200, {"saved": True})

    transport(monkeypatch, upstream)
    start = time.perf_counter()

    async def issue(i):
        corr = uuid.uuid4()
        body = {"accountId" if i % 2 else "account_id": 1000+i}
        result, ms = await send(client, api, body, 2000+i, corr)
        expected = "recovered" if i % 2 else "success"
        assert result["status"] == expected and calls[corr] == 1 + i % 2
        assert committed[corr] == {"account_id": 1000+i}
        timings["recovered" if i % 2 else "normal"].append(ms)

    # Two simultaneous clients per burst, below default IP and scope limits.
    previous = None
    for batch in range(61):
        previous = await pace_burst(previous)
        await asyncio.gather(issue(2*batch), issue(2*batch+1))
    elapsed = time.perf_counter()-start
    stats = (await client.get("analytics/operations")).json()
    assert stats["originals"] == len(committed) == 122
    assert stats["dispatches"] == sum(calls.values()) == 183
    assert stats["recovered"] == 61 and stats["uncertain"] == 0
    print("SOAK13", json.dumps(dict(seconds=round(elapsed, 2), requests=len(committed),
          dispatches=sum(calls.values()), model_calls=stats["escalated"],
          latency_ms={k: latency(v) for k, v in timings.items()})))


async def observe(client, monkeypatch, api, case, value):
    calls = []
    committed = []
    corr = uuid.uuid4()

    async def upstream(**kw):
        calls.append(kw)
        assert len(calls) <= 2 and kw["correlation_id"] == corr
        assert kw["url"] == f"https://orders.example.org/orders/{value}"
        assert kw["method"] == "PUT" and kw["query_params"] == {"region": "eu"}
        assert kw["headers"] == calls[0]["headers"]
        if len(calls) == 1:
            assert kw["body"] == case.payload(value)
            if case.status is None:
                raise UpstreamExecutionError(case.message)
            if case.name == "malformed":
                return response(kw, 200, {"saved": "yes"})
            if case.name == "business":
                return response(kw, 200, {"saved": True, "ok": False})
            return response(kw, case.status, {"error": case.message})
        if case.correct(kw["body"], value):
            committed.append(value)
            return response(kw, 200, {"saved": True})
        if case.name == "pending":
            return response(kw, 202, {"saved": True})
        if case.name == "false_ack":
            return response(kw, 200, {"saved": True, "success": False})
        return response(kw, 503, {"error": "unavailable"})

    transport(monkeypatch, upstream)
    result, ms = await send(client, api, case.payload(value), value, corr)
    assert calls and (result["status"] == "recovered") == bool(committed), (case.name, result["status"])
    if case.name in {"credentials", "forbidden", "malformed", "business"}:
        assert len(calls) == 1 and not result["llm_invoked"]
    if len(calls) == 2:
        assert calls[-1]["body"] in (case.payload(value), {
            "account_id": value, "profile": {"reference": f"order-{value}"}})
    return dict(case=case.name, won=bool(committed), sent=len(calls) == 2, model=result["llm_invoked"],
                status=result["status"], ms=round(ms, 2), correlation=str(corr))


async def test_benchmark(client, sessions, scopes, monkeypatch):
    from tests_integration.pilot_cases import CASES, baseline
    from app.config import get_settings
    # Prevent the default ten-call limit from biasing the final scenario.
    monkeypatch.setattr(get_settings(), "model_calls_per_minute", len(CASES))
    api = await install(client, sessions, scopes[0], integer_policy=True)
    rows = []
    scores = {}
    for i, case in enumerate(CASES):
        value = 700+i
        rows.append(await observe(client, monkeypatch, api, case, value))
    for name in ["B0", "B1", "B2", "B3", "P1"]:
        sent = wins = 0
        missed = []
        for i, case in enumerate(CASES):
            value = 700+i
            if name == "P1":
                executed, won = rows[i]["sent"], rows[i]["won"]
            else:
                retry = await baseline(name, case.failure, case.payload(value))
                executed = retry is not None
                won = executed and case.correct(retry, value)
            sent += executed
            wins += won
            if case.recoverable and not won:
                missed.append(case.name)
        scores[name] = dict(wins=wins, executed=sent, missed=missed)
    print("SCORE13", json.dumps(dict(scores=scores, recoverable=sum(c.recoverable for c in CASES),
          models=sum(r["model"] for r in rows), outcomes={r["case"]: r["status"] for r in rows},
          latency_ms=latency([r["ms"] for r in rows]))))
    assert scores["P1"]["wins"] >= scores["B2"]["wins"] >= scores["B1"]["wins"]
    assert not scores["P1"]["missed"]
    assert scores["P1"]["executed"] <= 9 and not next(r for r in rows if r["case"] == "outage")["sent"]
    assert scores["B0"]["executed"] == 0 and scores["B3"]["executed"] > 0


@pytest.mark.parametrize("holdout", [8431, 9527, 10659])
async def test_memory_split(client, sessions, scopes, monkeypatch, holdout):
    from tests_integration.pilot_cases import CASES
    pair = []
    for arm in (0, 1):
        api = await install(client, sessions, scopes[arm])
        if arm:
            for value in (11, 12, 13):
                assert (await observe(client, monkeypatch, api, CASES[0], value))["won"]
        trial = await observe(client, monkeypatch, api, CASES[0], holdout)
        trace = (await client.get("graph/executions/" + trial["correlation"])).json()
        hit = any(event["event"] == "MEMORY_HIT" for event in trace["audit"])
        assert trial["won"] and hit == bool(arm)
        pair.append((trial["model"], trial["ms"]))
    print("SPLIT13", holdout, pair)
    assert pair[0][0] and not pair[1][0]


async def test_untrusted_proposal_is_never_dispatched(client, sessions, scopes, monkeypatch):
    from app.recovery.llm.base import LLMCandidate, LLMInvocationResult
    from tests_integration.pilot_cases import CASES

    class Untrusted:
        async def generate_candidates(self, **kwargs):
            return LLMInvocationResult([LLMCandidate("host_change", [{"field": "host"}],
                                                     "unsafe", 1.0)], 1, 1, 1, True)

    api = await install(client, sessions, scopes[0])
    monkeypatch.setattr("app.recovery.orchestrator.get_llm_provider", Untrusted)
    trial = await observe(client, monkeypatch, api, next(c for c in CASES if c.name == "version"), 413)
    assert trial["model"] and not trial["sent"] and not trial["won"]
    trace = (await client.get("graph/executions/" + trial["correlation"])).json()
    assert any(e["event"] == "CANDIDATE_REJECTED" for e in trace["audit"])
    paid = await client.post("evaluation/runs", json=dict(name="scoped", baseline="B3-GROQ",
                                                           scenario_set="scenario_lab_v1"))
    assert (await client.post("evaluation/runs/" + paid.json()["id"] + "/execute")).status_code == 403
