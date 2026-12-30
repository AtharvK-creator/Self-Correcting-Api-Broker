"""Offline, hash-bound scoring of command-intent-v2. No access to any other benchmark."""
import json
from pathlib import Path
import sys
from collections import Counter

from .adapter import PLAN, dataset, fixtures, replay, plan, checksum, require, environment
from .metrics import groups, summarize, fit, bucket, reliability, rate
from .diagnostics import latency_intervals


def save(path, obj):
    data = (obj if isinstance(obj,str) else json.dumps(obj,sort_keys=True,indent=2,allow_nan=False))+"\n"
    if path.exists():
        require(path.read_bytes()==data.encode(),"Refusing to change "+path.name)
    else:
        with path.open("xb") as f:
            f.write(data.encode())


def verify_runs(root, dest):
    config = json.loads((dest/"baseline_freeze.json").read_text())
    require(config==environment(root/"phase16b1"),"Baseline implementation changed")
    cases = dataset(root/"scab-clean-calibration-v2")
    records,meta,ids = {},{},set()
    for mode in ("fixture","baseline","control"):
        m = meta[mode] = json.loads((dest/(mode+".json")).read_text())
        trace = dest/(mode+".jsonl")
        guard = m["guard"]
        require(m["mode"]==mode and m["passed"] and m["baseline"]==checksum(dest/"baseline_freeze.json")
                and checksum(trace)==m["digest"] and guard["blocked"]==5 and not guard["errors"]
                and guard["before"]==guard["after"] and guard["before"]["recovery_cases"]==0
                and guard["before"]["embedding_records"]==0,"Invalid execution receipt")
        rows = sorted(map(json.loads,trace.read_text().splitlines()),key=lambda r:r["index"])
        require(m["count"]==len(rows) and not ids.intersection(r["fixture"] for r in rows),"Scope drift")
        ids.update(r["fixture"] for r in rows)
        jobs = plan(fixtures(),"baseline") if mode=="fixture" else plan(cases,mode)
        replay(rows,list(jobs))
        records[mode] = rows
    arms = groups(records["baseline"],"arm")
    require(set(arms)=={"B0","B1","B2","B3","B4","B5"},"Arm inventory")
    for cohort in [*arms.values(),records["control"]]:
        require(len({r["scenario_id"] for r in cohort})==576 and
                [r["input_hash"] for r in cohort]==[r["input_hash"] for r in arms["B0"]],"Unpaired inputs")
        require(all(r["suppressed"]==int(r["result"]=="recovered") and
                    (r["mock"] or not r["invocations"]) for r in cohort),"Worker drift")
    return config,meta,arms,records["control"]


def equivalent(a,b):
    return all(a[k]==b[k] for k in ("scenario_id","input_hash","candidate","calls","replies","ledger",
                                    "result","win","abstain","unsafe","false_claim","duplicates"))


def disable_mock(pairs):
    return (all(equivalent(a,b) and not b["invocations"] for a,b in pairs)
            and any(a["invocations"] for a,b in pairs))


def grouped(rows, controls):
    # Twelve families crossed with four profiles. All four sibling faults in a contract
    # stay together. Exclude both the held family and the entire held template block.
    lookup = {r["scenario_id"]:r for r in controls}
    folds, used, pairs, pooled, pooled_only = [], set(), [], [], 0
    for family in groups(rows,"family"):
        for profile in groups(rows,"category"):
            train = [r for r in rows if r["family"]!=family and r["category"]!=profile]
            test = [r for r in rows if r["family"]==family and r["category"]==profile]
            for k in ("family","template","scenario_id","path"):
                require(not {r[k] for r in test}.intersection(r[k] for r in train),"Fold overlap")
            require(len(train)==396 and len(test)==12,"Unexpected blocked fold")
            table = fit(train)
            n = sum(r["corrected"] for r in train)
            prior = (sum(r["win"] for r in train)+1)/(n+2)
            off = disable_mock([(a,lookup[a["scenario_id"]]) for a in train])
            fold = dict(family=family,profile=profile,train=len(train),held=len(test),
                        train_dispatches=n,mock_disabled=off,held_wins=0,held_mock=0,held_changed=0)
            for r in test:
                sid = r["scenario_id"]
                require(sid not in used,"Repeated held row")
                used.add(sid)
                after = lookup[sid] if off else r
                fold["held_wins"] += after["win"]
                fold["held_mock"] += after["invocations"]
                fold["held_changed"] += not equivalent(r,after)
                if not r["corrected"]:
                    continue
                y = int(r["win"])
                pooled.append((prior,y))
                item = table.get(bucket(r))
                pooled_only += item is None
                pairs.append((item["probability"] if item else prior,y))
            folds.append(fold)
    require(len(used)==len(rows),"Missing holdouts")
    return dict(folds=folds,held_once=len(used),pooled_fallback=pooled_only,
                grouped=reliability(pairs),pooled=reliability(pooled),
                neutral=reliability([(.5,y) for p,y in pairs]))


def detail(rows):
    x = summarize(rows)
    n = len(rows)
    x.update(avoidance=rate(n-x["escalation"]["k"],n),generation=rate(x["proposals"],n),
             eligible_generation=rate(sum(r["eligible"] and bool(r["candidate"]) for r in rows),
                                      sum(r["eligible"] for r in rows)),
             duplicate_effects=rate(sum(r["duplicates"] for r in rows),n),
             retrieval_coverage=rate(sum(bool(r["ranking"]) for r in rows),n),
             attempts=Counter(len(r["calls"]) for r in rows))
    # With empty history lists and only one deterministic finalist, reciprocal ranks
    # are binary, so the same Wilson interval applies to the mean.
    x["mrr_ci95"] = x["recall"]["1"]["ci95"]
    return x


def measures(arms):
    result = {}
    for name, rows in arms.items():
        x = result[name] = dict(overall=detail(rows),latency_ci95_ms=latency_intervals(rows))
        for k in ("kind","template","family"):
            x[k] = {label:detail(part) for label,part in groups(rows,k).items()}
        x["kind"]["graph_transfer"] = dict(n=0,reason="No transfer scenarios in frozen inventory")
        x["graph_exclusive"] = rate(sum(r["win"] and not b["win"] and bool(r["reused"])
                                         for r,b in zip(rows,arms["B0"],strict=True)),sum(r["eligible"] for r in rows))
    return result


def sensitivity(rows,settings):
    # Reject-only counterfactuals. No dispatch can be authorized by the offline grid.
    eligible = [r for r in rows if r["corrected"]]
    require(all(len(r["gates"])==int(r["corrected"]) and not r["ranking"] for r in rows),
            "Need multi-candidate analysis")
    cutoffs = {}
    for t in PLAN["candidates"]:
        kept = [r for r in eligible if r["candidate"]["confidence"]>=t]
        wins = sum(r["win"] for r in kept)
        cutoffs[str(t)] = dict(recovery=rate(wins,sum(r["eligible"] for r in rows)),
                               coverage=rate(len(kept),len(rows)),precision=rate(wins,len(kept)),
                               unsafe=sum(r["unsafe"] for r in kept))
    variants = {}
    for change in ["base",*settings["weights"]]:
        w = settings["weights"].copy()
        if change!="base":
            w[change]+=PLAN["weight_shift"]
            w = {k:v/sum(w.values()) for k,v in w.items()}
        ranks = []
        for r in eligible:
            c = r["candidate"]
            penalty = settings["risk"].get({"parameter_rename":"rename","retry_after":"retry"}.get(c["action"]),
                                           settings["risk"]["default"])
            score = max(0,min(1,sum(c["signals"][k]*v for k,v in w.items())-penalty))
            if change=="base":
                require(abs(score-r["gates"][0]["score"])<1e-8,"Gate drift")
            ranks.append((score,r))
        variants[change] = dict(weights=w,score_range=[min(s for s,r in ranks),max(s for s,r in ranks)],
            sufficient={f"{t}/{e}":sum(s>=t and r["gates"][0]["evidence"]>=e and
                r["candidate"]["confidence"]>=.7*t for s,r in ranks)
                for t in PLAN["gate"] for e in PLAN["minimum"]})
    return dict(candidate_and_abstention=cutoffs,ranking_and_escalation=variants,
                graph_eligible={str(t):sum(bool(r["ranking"]) for r in rows) for t in PLAN["graph"]},
                note="No ranked alternatives or historical evidence. Empty gates still escalate if enabled.")


def diagram(title,values):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">'
             f'<title>{title}</title><rect width="800" height="500" fill="#fafbfd"/>'
             '<g fill="#122c46" font-family="Arial,sans-serif" font-size="15">'
             f'<text x="32" y="38" font-size="23" font-weight="bold">{title}</text>'
             '<text x="32" y="64">Verified recovery given dispatch   /   held-out predictions   /   10 bins</text>']
    for i in range(6):
        x,y = 88+64*i,410-64*i
        parts.append(f'<path d="M{x} 90V410 M88 {y}H408" stroke="#d8e2eb"/>'
                     f'<text x="{x}" y="433" text-anchor="middle">{i*20}%</text>'
                     f'<text x="78" y="{y+5}" text-anchor="end">{i*20}%</text>')
    parts.append('<path d="M88 410L408 90" stroke="#75899a" stroke-width="2" stroke-dasharray="7 6"/>'
                 '<text x="248" y="470" text-anchor="middle">Predicted probability</text>'
                 '<text transform="translate(19 250) rotate(-90)" text-anchor="middle">Observed fraction</text>')
    for j,b in enumerate(values["bins"]):
        x = 88+320*b["mean"]
        obs = b["observed"]
        lo,hi = obs["ci95"]
        parts.append(f'<path d="M{x} {410-320*lo}V{410-320*hi}" stroke="#05796f" stroke-width="4"/>'
                     f'<circle cx="{x}" cy="{410-320*obs["value"]}" r="7" fill="#05796f"/>'
                     f'<text x="455" y="{118+j*24}" font-weight="bold">{b["mean"]:.2%} predicted · {obs["k"]}/{obs["n"]} observed</text>')
    parts.append(f'<text x="455" y="177">Brier score   {values["brier"]:.6f}</text>'
                 f'<text x="455" y="204">ECE   {values["ece"]:.6f}</text>'
                 '<text x="455" y="266">Dashed line shows perfect calibration.</text>'
                 '<text x="455" y="290">Vertical bar shows the Wilson 95% CI.</text>'
                 '<text x="455" y="344">Only populated bins are shown.</text>'
                 '<text x="455" y="368">No failed dispatches were observed.</text>'
                 '<text x="455" y="392">Discrimination remains untested.</text></g></svg>')
    return "".join(parts)


def analyze(root,dest):
    config,meta,arms,control = verify_runs(root,dest)
    b0,b5 = arms["B0"],arms["B5"]
    paired = list(zip(b5,control,strict=True))
    off = disable_mock(paired)
    require(all(equivalent(a,b) or (a["calls"]==b["calls"] and a["win"]==b["win"] and
                a["result"]==b["result"] and a["ledger"]==b["ledger"]) for a,b in zip(b0,b5,strict=True)),
            "Review unmatched strategy outcomes")
    require(not any(r["false_claim"] or r["unsafe"] or r["duplicates"] for r in b0+b5+control),
            "Safety review required")
    cv = grouped(b5,control)
    before = measures(arms)
    after = dict(before)
    if off:
        after["B5"] = measures(dict(B0=b0,B5=control))["B5"]
    obj = dict(status="provisional machine labels, calibration only",baseline=meta["baseline"]["baseline"],
               traces=meta,protocol=PLAN,cross_validation=cv,sensitivity=sensitivity(b5,config["settings"]),
               paired=dict(n=len(b5),different=sum(not equivalent(a,b) for a,b in paired),
                           mock_candidates=sum(r.get("mock_candidates",0) for r in b5),
                           mock_saved=sum(a["invocations"]-b["invocations"] for a,b in paired),
                           mock_off_selected=off),methods={})
    for name,prior in before.items():
        a,b = prior["overall"],after[name]["overall"]
        obj["methods"][name] = dict(changes={k:b[k]["k"]-a[k]["k"] for k in
            ("recovery","precision","abstain","unsafe","false_claim","duplicate_effects","escalation")},
            origin="paired mock-off execution" if name=="B5" and off else "unchanged baseline trace")
    require(all(f["mock_disabled"]==off and not f["held_changed"] for f in cv["folds"]),"Unstable choice")
    calibration = dict(target=PLAN["target"],method=PLAN["score"],table=fit(b0),score_only=True,
                       production=False,unseen_policy="no deployment extrapolation",
                       grouped_diagnostic="unseen training buckets use pooled Beta(1,1)")
    frozen = dict(schema="scap.calibration.v2",implementation=config["base"],dataset=config["dataset"],
                  freeze=meta["baseline"]["baseline"],strategy="B0",production=False,learning=False,
                  settings=dict(config["settings"],mock="disabled" if off else config["settings"]["mock"]),
                  graph_artifacts=config["model"],calibration=calibration,
                  candidate_filter="existing policy only",reference_arm="B5",comparison=meta["control"]["digest"])
    for name,data in (("baseline_metrics",before),("calibrated_metrics",after),
                      ("calibration_comparison",obj),("frozen_configuration",frozen)):
        save(dest/(name+".json"),data)
        print(name,checksum(dest/(name+".json")))
    for label,title in (("neutral","Neutral reference"),("pooled","Pooled training estimate"),
                        ("grouped","Action and confidence estimate")):
        save(dest/("reliability_"+label+".svg"),diagram(title,cv[label]))


if __name__=="__main__":
    analyze(*map(Path,sys.argv[1:]))
