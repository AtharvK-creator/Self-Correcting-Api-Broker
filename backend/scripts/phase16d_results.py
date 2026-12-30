"""Close the preregistered schedule once. Refuse unexpected nonempty plans."""
from pathlib import Path
from hashlib import sha256
import json

root = Path(__file__).resolve().parents[2]
out = root/"docs/phase16d"


def get(name):
    return json.loads((out/(name+".json")).read_text())


def save(name,data):
    with (out/(name+".json")).open("x") as f:
        json.dump(data,f,indent=2)
        f.write("\n")


def main():
    frozen = get("freeze")
    for name,h in frozen["sha256"].items():
        if sha256((root/name).read_bytes()).hexdigest()!=h:
            raise ValueError(name)
    sources = get("dataset_eligibility_report")["sources"]
    if not sources or any(r["accepted"] or r["independent"] or
            r["original"]!=r["rejected"]+r["quarantined"] for r in sources.values()):
        raise ValueError("Unexpected schedule. Stop and require independent review.")
    arms = frozen["arms"]
    planned = sum(r["accepted"] for r in sources.values())*len(arms)
    with (out/"schedule.json").open("x") as f:
        json.dump(dict(precommit="fb67851145de17b76470e2353729e55b6d1629a9",
             eligibility_sha256=sha256((out/"dataset_eligibility_report.json").read_bytes()).hexdigest(),
             planned=planned,executed=0,interrupted=0,technical_reruns=0,
             status="closed_no_eligible_inputs",historical_data_substituted=False),f,indent=2)
    fields = """recovery repair retry precision candidates eligible_candidates abstain incorrect_abstention
    unsafe false_claim duplicate pending uncertain attempt_violation reuse graph_exclusive
    incorrect_transfer recall_1 recall_5 recall_10 mrr provider_invocation""".split()
    empty = {k:dict(k=None,n=0,value=None,ci95=None) for k in fields}
    empty.update(eligible=0,recoverable=0,successful_recoveries=None,upstream_calls=None,
                 latency_ms=dict(p50=None,p95=None,p99=None),cpu_seconds=None,peak_rss_kib=None)
    save("final_evaluation_metrics",dict(status="no observations",units="n is denominator, null is unobserved",
        datasets={name:{arm:empty for arm in arms} for name in sources}))
    pair = dict(pairs=0,arm_only=None,B0_only=None,both=None,neither=None,gain=None,
                ci95=None,mcnemar_p=None)
    save("strategy_comparison",dict(primary="B5 versus B0",reference="B0",
        by_dataset={name:{a:pair for a in arms[1:]} for name in sources}))
    save("graph_contribution",dict(final=dict(relevant_queries=0,eligible_transfers=0,
        memory_reuse=None,exclusive=None,incorrect=None,recall_at_k=None,mrr=None),
        reason="Contract novelty cannot establish a relevant correction or a successful transfer.",
        historical_development_only={a:{k:r[k] for k in ("history_reuse","transfer_only","exact_only",
            "transfer_errors","exclusive_vs_B0","B0_only")} for a,r in get("../accelerated/metrics").items()}))
    tests = ["Paired B5 minus B0 recovery","Verified memory increment","Sibling transfer increment",
             "B3 versus B2 retrieval","Joint recovery, precision and abstention","Latency and resource delta"]
    save("statistical_analysis",dict(supported=[],unsupported=[],inconclusive={
         "H"+str(i):dict(question=q,pairs=0,estimate=None,p=None,ci95=None)
         for i,q in enumerate(tests,1)},reason="No eligible pairs or clusters. No test, bootstrap or fit performed."))
    save("failure_analysis",dict(broker_failures=None,technical_interruptions=0,
        exclusion_counts={k:dict(n=v["rejected"],reason=v["reason"]) for k,v in sources.items()},
        warning="Eligibility exclusions are not failed broker executions."))


if __name__=="__main__":
    main()
