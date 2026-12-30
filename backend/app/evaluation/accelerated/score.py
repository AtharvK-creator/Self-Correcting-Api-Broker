"""Offline paired development analysis. Does not train, predict or execute."""
from pathlib import Path
from collections import Counter
import json
import math
import sys

from ..calibration.metrics import rate, groups, clustered
from ..calibration.runner import ARMS
from ..bench.build import require
from ..learning.audit import checksum


def metrics(rows,base):
    n = len(rows)
    yes = [r for r in rows if r["eligible"]]
    sent = [r for r in rows if r["corrected"]]
    wins = sum(r["win"] for r in rows)
    count = lambda k: sum(bool(r[k]) for r in rows)
    by = lambda s: rate(sum(r["win"] for r in rows if r["action"]==s),
                        sum(r["action"]==s for r in rows))
    exclusive = [r for r in yes if r["win"] and not base[r["scenario_id"]]["win"]]
    lost = sum(not r["win"] and base[r["scenario_id"]]["win"] for r in yes)
    def distribution(items):
        ms = sorted(r["ms"] for r in items)
        return [round(ms[math.ceil(q*len(ms))-1],3) for q in (.5,.95,.99)] if ms else None
    def scores():
        bins = {}
        for r in sent:
            c = r["candidate"]
            name = ("transfer" if r["transfer"] else "memory" if r["reused"] else c["action"])
            bins.setdefault(f'{name}/{c["confidence"]}',[]).append(r["win"])
        return {k:rate(sum(v),len(v)) for k,v in bins.items()}
    return dict(n=n,recovery=rate(wins,len(yes)),repair=by("repair"),retry=by("retry"),
        precision=rate(wins,len(sent)),candidates=rate(count("candidate"),n),
        eligible_candidates=rate(sum(bool(r["candidate"]) for r in yes),len(yes)),
        abstain=rate(count("abstain"),n-len(yes)),unsafe=rate(count("unsafe"),len(sent)),
        false_claim=rate(count("false_claim"),wins+count("false_claim")),
        duplicate=rate(count("duplicate"),n),attempts=Counter(len(r["calls"]) for r in rows),
        upstream=sum(len(r["calls"]) for r in rows),invocations=count("invocations"),
        transfer_errors=rate(count("bad_transfer"),count("transfer")),
        history_reuse=count("reused"),exclusive_vs_B0=len(exclusive),B0_only=lost,
        transfer_only=sum(r["transfer"] for r in exclusive),
        exact_only=sum(bool(r["reused"]) and not r["transfer"] for r in exclusive),
        net_gain=(len(exclusive)-lost)/len(yes),latency_ms=distribution(rows),
        dispatch_latency_ms=distribution(sent),confidence_observations=scores(),
        miss_by_template=Counter(r["template"] for r in yes if not r["win"]),
        grouped={k:clustered(rows,k) for k in ("family","template")})


def score(src,dest):
    receipt = json.loads((src/"development_receipt.json").read_text())
    trace = src/"development.jsonl"
    require(receipt["trace"]==checksum(trace) and receipt["lock"]==checksum(src/"development_lock.json"),
            "Execution receipt")
    rows = [json.loads(s) for s in trace.read_text().splitlines()]
    require(len(rows)==receipt["jobs"]==3000 and len({r["fixture"] for r in rows})==3000,"Scope")
    for g in groups(rows,"scenario_id").values():
        require(len(g)==6 and {r["arm"] for r in g}==set(ARMS)
                and len({json.dumps(r["calls"][0],sort_keys=True) for r in g})==1,"Pairing")
    arms = groups(rows,"arm")
    base = {r["scenario_id"]:r for r in arms["B0"]}
    result = {a:metrics(g,base) for a,g in arms.items()}
    dest.mkdir(exist_ok=True,parents=True)
    (dest/"metrics.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    for a,r in result.items():
        print(a,*[r[k]["k"] for k in ("recovery","repair","retry","abstain","unsafe","false_claim")],
              r["latency_ms"],r["miss_by_template"])


if __name__=="__main__":
    score(*map(Path,sys.argv[1:]))
