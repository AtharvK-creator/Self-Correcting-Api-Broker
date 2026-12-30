"""Read-only audit over development projections and authorized v1 validation."""
from collections import Counter
from pathlib import Path
import json

from .independent import inventory, require, checksum, fingerprint
from .inputs import inspect
from ..bench.leakage import Audit, read, signatures, terms
from ..learning.retrieve import Index
from ..development.sources import key


def features(r):
    w = r["original_request"]
    f = r["observable_failure"]
    msg = f["body"]["code"]
    values = signatures(w["method"],w["path"],w["query"],w["body"],f["status"],msg,None)
    values.update(wire=fingerprint(w),family=r["api_family"],rule=r["failure_template_id"],
                  contract=fingerprint(r["contract"]),identifier=r["scenario_id"])
    for fix in r["allowed_corrections"]:
        edit = signatures(w["method"],w["path"],w["query"],w["body"],f["status"],msg,
                          [fix["query"],fix["body"]])
        for k in ("edit","pattern"):
            if edit[k]:
                values[k] = edit[k]
    return {(k,v) for k,v in values.items() if v is not None},terms(w["path"],*w["body"],*w["query"],msg)


def compare(cases,old):
    keys,words = zip(*(features(r) for r in old))
    known = set.union(*keys)
    matches = Counter()
    nearest = []
    for c in cases:
        items,tokens = features(c)
        matches.update(k for k,v in items & known)
        nearest.append(max(len(tokens & w)/len(tokens | w) for w in words))
    return dict(records=len(old),hits={k:matches[k] for k in sorted({k for k,v in known})},
                max_jaccard=max(nearest),above_or_equal_80=sum(x>=.8 for x in nearest))


def audit():
    root = Path.cwd().parent
    out = root/"out"
    dest = out/"phase16c3"
    lock = json.loads((dest/"fixture.json").read_text())
    require(lock["count"]==36 and checksum(dest/"fixture.jsonl")==lock["digest"]
            and checksum(dest/"evaluation_protocol.md")==lock["lock"]["protocol"],"Fixture")
    cases,checks = inventory(out/"scab-bench-v1")
    old,_ = inspect(out/"scab-bench-v1")
    fresh = out/"scab-clean-calibration-v2/cases.jsonl"
    require(checksum(fresh)=="bdac754075d8154e24029ad4dde3411e64015c8de971f23318bcfac964cc8839","Fresh digest")
    index = Index(out/"phase16b1")
    base = Audit(root)
    for r in index.records.values():
        base.observe("memory",r["method"],r["path"],r["request"],r["status"],r["error"],r["target"],r["query"])
    hits = Counter()
    for c in cases:
        hits.update(base.check(c,"independent_validation"))
    ops = {key([c["contract"]["info"],c["original_request"]["method"],c["original_request"]["path"]])
           for c in cases}
    results = dict(validation=checks,development=base.counts,development_hits=hits,
                   max_development_jaccard=max(base.nearest.values()),within_or_generic=base.hits,
                   old_calibration=compare(cases,old),fresh=compare(cases,list(read(fresh))),
                   operation_keys=len(ops),memory_operations=len(index.operations),
                   memory_overlap=len(ops & index.operations.keys()))
    (dest/"validation_leakage_audit.json").write_text(json.dumps(results,indent=2)+"\n")
    print(results)


if __name__=="__main__":
    audit()
