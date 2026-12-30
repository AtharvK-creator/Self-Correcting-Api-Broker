"""Paired development diagnostics. Read-only with respect to the provisional calibration freeze."""
from collections import Counter
import json
from pathlib import Path
import sys

from .inputs import inspect
from .metrics import clustered, groups, load_trace, summarize
from ..bench.build import require
from ..learning.audit import checksum


def compare(root, old, new):
    cases, checks = inspect(root)
    require(checksum(old/"selected.json")=="30049131c3809531a040e3c9b1e7f922b10a7acce987c9c5173eb72a66adc7a4"
            and checksum(old/"metrics.json")=="4aecfcebe45fb56686bfe9c848158c87cc84540d1ac4e95f3018dbdd326f4f99",
            "Original calibration changed")
    freeze = json.loads((old/"selected.json").read_text())
    prior = old.parent/"phase16c"/"frozen.json"
    require(checksum(prior)==freeze["freeze"],"Model manifest drift")
    artifacts = json.loads(prior.read_text())["artifacts"]
    for name in ("eligible.tsv","evidence.tsv","node2vec-v1-ids.json","node2vec-v1.npy","positive.jsonl"):
        require(checksum(old.parent/"phase16b1"/name)==artifacts[name],"Graph artifact drift")
    report = dict(status="development only, provisional machine labels", methods={}, traces={})
    runs = []
    for folder in (old,new):
        raw = {}
        digests = {}
        for mode in ("check","baseline","control"):
            raw[mode],digests[mode] = load_trace(folder,mode,cases,checks)
        if folder==old:
            require(digests==freeze["traces"],"Baseline trace drift")
        report["traces"][folder.name] = digests
        runs.append(dict(groups(raw["baseline"],"arm"),control=raw["control"]))

    before, after = runs
    for arm,rows in after.items():
        prior_rows = before[arm]
        pairs = list(zip(prior_rows,rows,strict=True))
        require(all(a["scenario_id"]==b["scenario_id"] for a,b in pairs),"Pair drift")
        detail = dict(before=summarize(prior_rows),after=summarize(rows),
                      gained=sum(b["win"] and not a["win"] for a,b in pairs),
                      lost=sum(a["win"] and not b["win"] for a,b in pairs))
        for key in ("category","template","family"):
            detail[key] = {k:dict(before=summarize(groups(prior_rows,key)[k]),after=summarize(v))
                           for k,v in groups(rows,key).items()}
        detail["bootstrap"] = {k:clustered(rows,k) for k in ("template","family")}
        report["methods"][arm] = detail

    misses, calls = [], []
    for a,b,c in zip(before["B5"],after["B5"],after["control"],strict=True):
        require(a["scenario_id"]==c["scenario_id"],"Control drift")
        item = dict(id=a["scenario_id"],template=a["template"],category=a["category"],
                    original_proposal=bool(a["candidate"]),new_action=(b["candidate"] or {}).get("action"),
                    failure=b.get("failure_class"),gates=b["gates"],win=b["win"],control_win=c["win"])
        if a["eligible"] and not a["win"]:
            misses.append(item)
        if a["invocations"]:
            calls.append(dict(item,invocations=b["invocations"],returned=b.get("mock_candidates"),
                              same_wire=b["calls"]==c["calls"]))
    report.update(misses=misses,mock_audit=calls,miss_counts=Counter(x["template"] for x in misses))
    blob = (json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
    target = new/"comparison.json"
    if target.exists():
        require(target.read_bytes()==blob,"Comparison drift")
    else:
        with target.open("xb") as stream:
            stream.write(blob)
    print(checksum(target))


if __name__=="__main__":
    compare(*map(Path,sys.argv[1:]))
