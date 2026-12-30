"""Read only verified traces. No imports from the running broker or dataset generators."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import sys

from .inputs import HASHES, inspect
from .runner import plan, score
from ..bench.build import require, replay
from ..learning.audit import checksum


def rate(k, n):
    if not n:
        return dict(k=k,n=n,value=None,ci95=None)
    p = k/n
    z = 1.95996398454
    mid = p + z*z/(2*n)
    half = z*math.sqrt((p*(1-p)+z*z/(4*n))/n)
    return dict(k=k,n=n,value=p,ci95=[max(0,(mid-half)/(1+z*z/n)),min(1,(mid+half)/(1+z*z/n))])


def summarize(rows):
    n = len(rows)
    count = lambda key: sum(bool(r[key]) for r in rows)
    won, sent, eligible = map(count, ("win","corrected","eligible"))
    claims = won+count("false_claim")
    require(not any(r["ranking"] or r["reused"] for r in rows), "Cold-start metrics only")
    def latency(key):
        v = sorted(r[key] for r in rows)
        return [v[math.ceil(n*q/100)-1] for q in (50,95,99)]
    # B0 uses the pre-dispatch deterministic proposal. The other arms have empty retrieval lists.
    hit = rate(count("hit"),eligible)
    return dict(n=n,recovery=rate(won,eligible),all_requests=rate(won,n),precision=rate(won,sent),
                coverage=rate(sent,n),abstain=rate(count("abstain"),n-eligible),
                false_claim=rate(count("false_claim"),claims),unsafe=rate(count("unsafe"),sent),
                false_transfer=rate(0,0),reuse=rate(count("reused"),n),escalation=rate(count("invocations"),n),
                invocations=sum(r["invocations"] for r in rows),suppressed=sum(r["suppressed"] for r in rows),
                recall={str(k):hit for k in (1,5,10)},mrr=hit["value"],unresolved=count("unresolved"),
                proposals=count("candidate"),broker_ms=latency("ms"),lookup_us=latency("lookup_us"))


def groups(rows, key):
    return {x:[r for r in rows if r[key]==x] for x in sorted({r[key] for r in rows})}


def clustered(rows, key):
    # Whole-family and whole-template resampling, retaining all requests in each sampled block.
    rng = random.Random(1602)
    blocks = [(sum(r["win"] for r in block),sum(r["eligible"] for r in block))
              for block in groups(rows,key).values()]
    samples = []
    for _ in range(5000):
        wins,total = map(sum,zip(*rng.choices(blocks,k=len(blocks))))
        if total:
            samples.append(wins/total)
    samples.sort()
    return dict(groups=len(blocks),valid=len(samples),
                ci95=[samples[int(q*len(samples))] for q in (.025,.975)] if samples else None)


def bucket(r):
    c = r["candidate"]
    return f'{c["provenance"]}/{c["action"]}/{min(9, int(10*c["confidence"]))}'


def fit(rows):
    counts = {}
    for r in rows:
        if r["corrected"]:
            require(r["candidate"]["passed"] and not r["unsafe"], "Unsafe fit")
            k = bucket(r)
            wins,n = counts.get(k,(0,0))
            counts[k] = wins+int(r["win"]),n+1
    return {k:dict(wins=w,n=n,probability=(w+1)/(n+2)) for k,(w,n) in sorted(counts.items())}


def probability(table, row):
    """Offline diagnostic only. Never authorize a dispatch or fill missing support."""
    candidate = row.get("candidate")
    if not candidate or not candidate["passed"] or row["unsafe"] or not row["corrected"]:
        return None
    require(0 <= candidate["confidence"] <= 1, "Invalid confidence")
    return table.get(bucket(row), {}).get("probability")


def reliability(pairs):
    bins = []
    for i in range(10):
        values = [(p,y) for p,y in pairs if min(9,int(p*10))==i]
        if values:
            n = len(values)
            bins.append(dict(bin=i,mean=sum(p for p,y in values)/n,observed=rate(sum(y for p,y in values),n)))
    n = len(pairs)
    return dict(n=n,bins=bins,brier=sum((p-y)**2 for p,y in pairs)/n if n else None,
                ece=sum(abs(b["mean"]-b["observed"]["value"])*b["observed"]["n"] for b in bins)/n if n else None)


def crossfit(rows,key):
    pairs = []
    unsupported = 0
    folds = {}
    for name,held in groups(rows,key).items():
        table = fit([r for r in rows if r[key]!=name])
        subset = []
        for r in held:
            if r["corrected"]:
                estimate = probability(table,r)
                if estimate is not None:
                    subset.append((estimate,int(r["win"])))
                else:
                    unsupported += 1
        pairs.extend(subset)
        folds[name] = reliability(subset)
    return dict(folds=folds,unsupported=unsupported,estimate=reliability(pairs),
                neutral=reliability([(.5,y) for _,y in pairs]))


def sweep(rows, config):
    sent = [r for r in rows if r["candidate"]]
    require(sum(len(r["gates"]) for r in rows)==len(sent) and
            all(len(r["gates"])==1 for r in sent), "Unexpected gate population")
    variants = {}
    for cutoff in (0,.55,.65,.7,.75,.8,1):
        keep = [r for r in sent if r["candidate"]["confidence"]>=cutoff]
        variants[str(cutoff)] = dict(proposal_yield=rate(sum(r["win"] for r in keep),len(keep)),
                                     precision=rate(sum(r["win"] for r in keep),sum(r["corrected"] for r in keep)),
                                     coverage=rate(len(keep),len(rows)))
    counts = {}
    for change in ("base","graph","history","failure","schema","provenance","risk"):
        w = config["ranking"].copy()
        if change in w:
            w[change] += .05
            w = {k:v/sum(w.values()) for k,v in w.items()}
        for t in (.55,.65,.75):
            for minimum in (1,2,3):
                passed = 0
                for r in sent:
                    gate, = r["gates"]
                    s = r["candidate"]["signals"]
                    score = sum(w[k]*s[v] for k,v in zip(("graph","history","schema","failure","provenance"),
                                ("graph_similarity","historical_success","schema_compatibility","failure_match","provenance_quality")))
                    if change=="base":
                        require(abs(gate["score"]-score)<1e-8, "Confidence arithmetic")
                    passed += score-.05*(change=="risk")>=t and gate["evidence"]>=minimum
                counts[f"{change}/{t}/{minimum}"] = passed
    return dict(precision_coverage=variants,sufficient=counts,
                graph_support={str(t):sum(bool(r["ranking"]) for r in rows) for t in (.7,.8,.9)})


def load_trace(dest,mode,cases,checks):
    meta = json.loads((dest/(mode+".json")).read_text())
    path = dest/(mode+".jsonl")
    guard = meta["isolation"]
    require(meta["verified"] and meta["integrity"]==checks and guard["before"]==guard["after"]
            and guard["blocked"]==5 and guard["errors"]==0 and checksum(path)==meta["sha256"],"Unverified trace")
    rows = sorted(map(json.loads,path.read_text().splitlines()),key=lambda r:r["index"])
    require(len(rows)==meta["count"], "Trace size")
    for i,(r,(case,arm,mock)) in enumerate(zip(rows,plan(cases,mode),strict=True)):
        require((r["index"],r["scenario_id"],r["arm"],r["mock"])==(i,case["scenario_id"],arm,mock)
                and r["calls"][0]==case["original_request"] and len(r["calls"])<=2
                and not r["unsafe"] and not r["false_claim"], "Trace mismatch")
        correction = r["calls"][1] if len(r["calls"])==2 else None
        observed = (*replay(case, correction, r["wait"]), r["wait"])
        require(score(case,r,observed)==r,"Independent replay discrepancy")
    return rows,meta["sha256"]


def analyze(root,model,dest):
    cases,checks = inspect(root)
    frozen = model.parent/"phase16c"/"frozen.json"
    require(checksum(frozen)=="509eec464ff244c4a94a9cf86301ffaaed08971df7ff0fe4e7f81b6fcbc8920d","Freeze drift")
    cfg = json.loads(frozen.read_text())
    for name in ("eligible.tsv","evidence.tsv","node2vec-v1-ids.json","node2vec-v1.npy","positive.jsonl"):
        require(checksum(model/name)==cfg["artifacts"][name],"Artifact drift")
    data, traces = {}, {}
    for mode in ("check","baseline","control"):
        data[mode], traces[mode] = load_trace(dest,mode,cases,checks)
    arms = groups(data["baseline"],"arm")
    base, control = arms["B5"], data["control"]
    paired = Counter()
    for a,b in zip(base,control,strict=True):
        require(a["scenario_id"]==b["scenario_id"] and b["invocations"]==0,"Invalid control")
        paired["changed"] += any(a[k]!=b[k] for k in ("result","calls","candidate","win","abstain","unsafe","false_claim"))
        paired["saved_calls"] += a["invocations"]
    choose = paired["changed"]==0 and paired["saved_calls"]>0
    rows = control if choose else base
    config = dict(status="provisional machine-verified, human review deferred",arm="B5",
                  mock_enabled=not choose,production=False,inputs=HASHES,freeze=checksum(frozen),traces=traces,
                  target="verified recovery given safe dispatch",bucket="provenance/action/confidence decile",
                  prior=[1,1],unsupported=None,score_only=True,table=fit(rows))
    results = dict(paired=paired,methods={},sweep=sweep(rows,cfg),
                   crossfit={key:crossfit(rows,key) for key in ("family","template")})
    for name,group in {**arms,"control":control}.items():
        detail = results["methods"][name] = dict(total=summarize(group))
        for key in ("category","family","template"):
            detail[key] = {k:summarize(v) for k,v in groups(group,key).items()}
        detail["recovery_bootstrap"] = {k:clustered(group,k) for k in ("family","template")}
    for name,obj in (("selected",config),("metrics",results)):
        blob = (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
        path = dest/(name+".json")
        if path.exists():
            require(path.read_bytes()==blob, "Existing result differs")
        else:
            with path.open("xb") as stream:
                stream.write(blob)
        print(name,hashlib.sha256(blob).hexdigest())


if __name__=="__main__":
    analyze(*map(Path,sys.argv[1:]))
