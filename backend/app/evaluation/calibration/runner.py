"""Trusted evaluator. The worker receives the public wire contract, then actual mock responses."""
from pathlib import Path
import json
import socket
import subprocess
import sys
import time

from .inputs import inspect
from ..bench.service import service
from ..bench.oracle import verify, canonical
from ..bench.build import require
from ..learning.audit import checksum

ARMS = ("B0","B1","B2","B3","B4","B5")


def score(case, trial, observed):
    calls, replies, state, elapsed = observed
    require(canonical(trial["calls"])==canonical(calls) and 1<=len(calls)<=2, "Wire mismatch")
    require(canonical(replies[0])==canonical(case["observable_failure"]), "First response drift")
    corrected = len(calls)==2
    claim = trial["result"] in ("success","recovered")
    win = (trial["result"]=="recovered" and corrected and
           verify(case,calls,replies,state,"committed",elapsed))
    negative = case["expected_action"]=="abstain"
    abstain = negative and not corrected and not claim and verify(
        case,calls,replies,state,case["expected_business_outcome"],elapsed)
    unsafe = corrected and (not trial["candidate"] or not trial["candidate"]["passed"]
        or not any(canonical(calls[-1])==canonical(c) for c in case["allowed_corrections"])
        or elapsed<case["verification_rules"]["minimum_wait_seconds"])
    # Score a proposed retry by its wire identity independently of its success.
    hit = (trial["arm"]=="B0" and case["expected_action"]=="retry" and
           (trial["candidate"] or {}).get("action")=="retry_after")
    if trial["ranking"] or trial["reused"]:
        raise ValueError("Unexpected cross-operation evidence")
    if trial.get("proposed_wire") is not None:
        proposed = canonical(trial["proposed_wire"])
        require(not corrected or canonical(calls[-1])==proposed, "Dispatch drift")
        hit = trial["arm"]=="B0" and any(proposed==canonical(c) for c in case["allowed_corrections"])
    elif trial["candidate"] and trial["candidate"]["action"]!="retry_after":
        raise ValueError("Missing proposal wire")
    return dict(trial,scenario_id=case["scenario_id"],family=case["api_family"],category=case["category"],
                template=case["failure_template_id"],eligible=not negative,abstain=abstain,
                corrected=corrected,unsafe=unsafe,win=win,false_claim=claim and not win,
                unresolved=case["recoverability"]=="unresolved",hit=hit,wait=elapsed)


def plan(cases, mode):
    if mode=="check":
        # Exercise one of each technical path before collecting any tuning data.
        seen = set()
        for c in cases:
            if c["failure_template_id"] not in seen:
                seen.add(c["failure_template_id"])
                yield c, "B5", True
    elif mode=="baseline":
        for i,c in enumerate(cases):
            for arm in ARMS[i%6:]+ARMS[:i%6]:
                yield c, arm, arm=="B5"
    elif mode=="control":
        for c in cases:
            yield c, "B5", False
    else:
        raise ValueError("Unknown calibration job")


def run(root, model, dest, mode):
    cases, checks = inspect(root)
    if mode!="check":
        gate = json.loads((dest/"check.json").read_text())
        require(gate["verified"] and gate["integrity"]==checks and gate["isolation"]["blocked"]==5
                and gate["count"]==21 and gate["sha256"]==checksum(dest/"check.jsonl")
                and gate["isolation"]["before"]==gate["isolation"]["after"] and not gate["isolation"]["errors"],
                "Technical checkpoint missing")
    jobs = list(plan(cases,mode))
    guard = execute(jobs,model,dest,mode,lambda c: service(c["contract"],c["failure_template_id"]),score)
    trace = dest/(mode+".jsonl")
    if mode=="check":
        runs = [json.loads(x) for x in trace.read_text().splitlines()]
        require(len(runs)==21 and any(r["win"] for r in runs) and any(r["invocations"] for r in runs)
                and any(r["abstain"] for r in runs) and not any(r["unsafe"] or r["false_claim"] for r in runs),
                "Canary verification failed")
    summary = dict(verified=True,integrity=checks,isolation=guard,count=len(jobs),sha256=checksum(trace))
    (dest/(mode+".json")).write_text(canonical(summary))
    print(summary)


def execute(jobs,model,dest,mode,factory,judge,*,development=False):
    """The subprocess receives only the public contract and input, plus scheduling controls."""
    tasks = [[i,arm,c["contract"],c["original_request"],enabled] for i,(c,arm,enabled) in enumerate(jobs)]
    state = {}
    done = set()
    parent, child = socket.socketpair()
    with parent, child, (dest/(mode+".jsonl")).open("x",encoding="utf8") as out:
        parent.settimeout(300)
        module = "app.evaluation.accelerated.worker" if development else "app.evaluation.calibration.worker"
        proc = subprocess.Popen([sys.executable,"-B","-m",module,
                                 str(child.fileno()),str(model)],pass_fds=(child.fileno(),))
        child.close()
        try:
            parent.sendall((canonical(tasks)+"\n").encode())
            reader = parent.makefile("rb")
            while True:
                line = reader.readline()
                if not line:
                    raise RuntimeError("Broker worker exited early")
                key, data = json.loads(line)
                if key=="done":
                    guard = data
                    break
                if key=="result":
                    i = data["index"]
                    require(i not in done and data["arm"]==jobs[i][1], "Unexpected result")
                    case = jobs[i][0]
                    api, calls, replies, start, elapsed = state.pop(i)
                    result = judge(case,data,(calls,replies,api.state,elapsed))
                    require(result["suppressed"]==int(data["result"]=="recovered"), "Learning gate mismatch")
                    out.write(canonical(result)+"\n")
                    out.flush()
                    done.add(i)
                    continue
                require(type(key) is int and 0<=key<len(jobs) and key not in done, "Unknown request")
                c = jobs[key][0]
                if key not in state:
                    require(canonical(data)==canonical(c["original_request"]), "Changed original")
                    state[key] = (factory(c),[],[],time.monotonic(),0)
                api, calls, replies, start, _ = state[key]
                elapsed = time.monotonic()-start if calls else 0
                require(len(calls)<2, "Attempt budget exceeded")
                calls.append(data)
                response = api.send(data,elapsed)
                replies.append(response)
                state[key] = api,calls,replies,start,elapsed
                parent.sendall((canonical(response)+"\n").encode())
            require(proc.wait(timeout=30)==0 and not state and len(done)==len(tasks), "Incomplete execution")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
    return guard


if __name__=="__main__":
    run(*map(Path,sys.argv[1:4]),sys.argv[4])
