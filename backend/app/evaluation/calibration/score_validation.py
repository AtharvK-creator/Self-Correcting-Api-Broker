"""Offline summaries for completed independent traces. No broker execution."""
from collections import Counter
from pathlib import Path
import json

from .independent import ARMS, require, checksum
from .metrics import rate, summarize, groups, clustered, reliability, probability, bucket
from .diagnostics import latency_intervals


def summary(rows):
    result = summarize(rows)
    # Retrieval relevance cannot be assigned to an empty evidence pool.
    for k in ("recall","mrr","false_transfer"):
        result.pop(k)
    eligible = [r for r in rows if r["eligible"]]
    attempts = Counter(len(r["calls"]) for r in rows)
    result.update(attempts=attempts,upstream=sum(k*v for k,v in attempts.items()),
                  candidates=rate(result["proposals"],len(rows)),
                  eligible_candidates=rate(sum(bool(r["candidate"]) for r in eligible),len(eligible)),
                  incorrect_abstention=rate(sum(not r["corrected"] for r in eligible),len(eligible)),
                  outcomes=Counter(r["result"] for r in rows))
    for key in ("duplicate","pending","late","unresolved"):
        result[key+"_rate"] = rate(sum(r[key] for r in rows),len(rows))
    return result


def diagnostic(rows,table):
    dispatch = [r for r in rows if r["eligible"] and r["corrected"]]
    pairs = [(probability(table,r),r["win"]) for r in dispatch if probability(table,r) is not None]
    curve = []
    for p in sorted({p for p,y in pairs},reverse=True):
        ys = [y for q,y in pairs if q>=p]
        curve.append(dict(minimum=p,risk=rate(len(ys)-sum(ys),len(ys)),
                          coverage=rate(len(ys),sum(r["eligible"] for r in rows))))
    return dict(**reliability(pairs),risk_coverage=curve,dispatches=len(dispatch),
                unsupported=Counter(bucket(r) for r in dispatch if probability(table,r) is None),
                confidence={label:Counter(str(r["candidate"]["confidence"]) for r in dispatch if r["win"]==y)
                            for label,y in (("success",True),("unsuccessful",False))})


def contrast(rows,base):
    eligible = [r for r in rows if r["eligible"]]
    deltas = [dict(r,win=int(r["win"])-int(base[r["scenario_id"]]["win"])) for r in eligible]
    diff = [r["win"] for r in deltas]
    return dict(n=len(diff),arm_only=diff.count(1),B0_only=diff.count(-1),
                both=sum(r["win"] for r in eligible)-diff.count(1),
                neither=len(diff)-sum(r["win"] for r in eligible)-diff.count(-1),
                gain=sum(diff)/len(diff) if diff else None,
                intervals={k:clustered(deltas,k) for k in ("template","family")} if diff else {})


def graph(rows,base):
    subset = [r for r in rows if r["category"]=="graph"]
    n = len(subset)
    require(not any(r["ranking"] or r["reused"] for r in rows),"Requires independent relevance")
    return dict(targets=n,recoverable=sum(r["eligible"] for r in subset),eligible_history=0,
                paired=contrast(subset,base),recovery=summary(subset)["recovery"],
                evidence_exclusive_wins=0,incorrect_transfers=0,false_transfer=rate(0,0),
                memory_hits=rate(0,n if rows[0]["arm"]!="B0" else 0),
                proposal_match=rate(sum(r["hit"] for r in subset),
                                    sum(r["eligible"] for r in subset) if rows[0]["arm"]=="B0" else 0),
                recall={str(k):None for k in (1,5,10)},mrr=None)


def failures(rows):
    causes = Counter(dict.fromkeys([
        "missing_contract_metadata","unsupported_transformation","candidate_generation",
        "insufficient_history","graph_retrieval","confidence_gating","policy_restriction",
        "incorrect_selection","upstream_failure","unverifiable","infrastructure"],0))
    templates = {}
    late = []
    for r in rows:
        if r["win"] or r["abstain"]:
            continue
        if r["late"] and r["false_claim"]:
            cause = "unverifiable"
            late.append({k:r[k] for k in ("index","wait","commits","final_status","template")})
        elif r["candidate"] and not r["corrected"] and r["arm"] in ("B1","B2","B3","B4"):
            cause = "insufficient_history"
        elif r["category"]=="graph" and not r["candidate"]:
            cause = "insufficient_history"
        elif r["action"]=="repair" and not r["candidate"]:
            cause = "unsupported_transformation"
        else:
            raise ValueError("Unclassified outcome")
        causes[cause] += 1
        templates.setdefault(r["template"],Counter())[cause] += 1
    return dict(primary=causes,by_template=templates,late_claims=late,
                no_finalist=sum(r["eligible"] and not r["candidate"] for r in rows),
                history_veto=sum(bool(r["candidate"]) and not r["corrected"] for r in rows))


def main():
    dest = Path("../out/phase16c3")
    def load(name):
        return json.loads((dest/(name+".json")).read_text())
    def save(name,obj):
        (dest/(name+".json")).write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
    meta = load("validation")
    trace = dest/"validation.jsonl"
    require(checksum(trace)==meta["digest"] and meta["lock"]==load("fixture")["lock"]
            and not load("validation_leakage_audit")["memory_overlap"],"Evidence")
    rows = [json.loads(line) for line in trace.read_text().splitlines()]
    arms = groups(rows,"arm")
    require(len(rows)==meta["count"]==2400 and tuple(arms)==ARMS and
            all(len(g)==6 and {r["arm"] for r in g}==set(ARMS) and
                len({json.dumps(r["calls"][0],sort_keys=True) for r in g})==1
                for g in groups(rows,"scenario_id").values()),"Pairing")
    base = {r["scenario_id"]:r for r in arms["B0"]}
    config = load("frozen_configuration")
    require(checksum(dest/"frozen_configuration.json")==meta["lock"]["config"],"Config")
    calibration = json.loads(Path("../docs/phase16c2_fresh/calibrated_metrics.json").read_text())
    save("independent_validation_metrics",{a:dict(**summary(g),latency_ci95_ms=latency_intervals(g),
         recovery_cluster={k:clustered(g,k) for k in ("family","template")}) for a,g in arms.items()})
    save("strategy_comparison",{a:dict(**contrast(g,base),fresh=calibration[a]["overall"]["recovery"],
         independent=summary(g)["recovery"]) for a,g in arms.items()})
    save("category_performance",{k:{label:{a:summary(block) for a,block in groups(g,"arm").items()}
         for label,g in groups(rows,k).items()} for k in ("category","family","template","action")})
    save("graph_contribution",{a:graph(g,base) for a,g in arms.items()})
    save("failure_analysis",{a:failures(g) for a,g in arms.items()})
    save("confidence_generalization",{a:diagnostic(g,config["calibration"]["table"]) for a,g in arms.items()})


if __name__=="__main__":
    main()
