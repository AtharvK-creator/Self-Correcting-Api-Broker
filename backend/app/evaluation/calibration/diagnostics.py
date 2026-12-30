"""Development-only graph diagnostics. Nearest foreign records never enter the broker."""
import json
from collections import Counter
import sys
from pathlib import Path
import networkx as nx
import numpy as np

from ..learning.retrieve import Index
from ..learning.experiment import features
from ..learning.audit import checksum
from ..bench.build import require
from .inputs import inspect
from .metrics import rate, load_trace, summarize, groups
from .transfer import probes


def latency_intervals(rows):
    """Resample whole API families together to preserve within-family dependence."""
    blocks = [np.array([r["ms"] for r in group]) for group in groups(rows,"family").values()]
    rng = np.random.default_rng(721)
    samples = []
    for draw in rng.integers(0,len(blocks),(2000,len(blocks))):
        samples.append(np.percentile(np.concatenate([blocks[i] for i in draw]),[50,95,99],method="inverted_cdf"))
    return np.percentile(samples,[2.5,97.5],axis=0).T.tolist()


def audit(root,dest=None):
    src = root/"scab-bench-v1"
    cases,checks = inspect(src)
    dest = dest or root/"phase16c2-intelligence-confirm"
    previous = root/"phase16c2-remediation"
    require(checksum(previous/"comparison.json")=="5339760ac5a2f5c923d5842a74dcf51ab0a756650e006d352825ad7a43c258ee"
            and checksum(previous/"baseline.jsonl")=="f7cbad6c7c81fdd308514be1cac780cedfd7582cbe2fa7ee83c4523c2a81f04c",
            "Remediation reference drift")
    load_trace(dest,"check",cases,checks)
    runs,trace = load_trace(dest,"baseline",cases,checks)
    control,ctl = load_trace(dest,"control",cases,checks)
    old = groups(load_trace(previous,"baseline",cases,checks)[0],"arm")
    arms = groups(runs,"arm")
    methods = {}
    for arm,rows in arms.items():
        vals = summarize(rows)
        vals["latency_ci95_ms"] = latency_intervals(rows)
        vals["categories"] = {k:summarize(v) for k,v in groups(rows,"category").items()}
        vals["generation"] = rate(vals["proposals"],len(rows))
        vals["eligible_proposals"] = rate(sum(r["eligible"] and bool(r["candidate"]) for r in rows),
                                          sum(r["eligible"] for r in rows))
        vals["retrieval"] = rate(sum(bool(r["ranking"]) for r in rows),len(rows))
        vals["changed_results"] = sum(r["result"]!=s["result"] for r,s in zip(rows,old[arm],strict=True))
        methods[arm] = vals
    model = root/"phase16b1"
    manifest = root/"phase16c"/"frozen.json"
    require(checksum(manifest)=="509eec464ff244c4a94a9cf86301ffaaed08971df7ff0fe4e7f81b6fcbc8920d","Freeze drift")
    artifacts = json.loads(manifest.read_text())["artifacts"]
    for name in ("eligible.tsv","evidence.tsv","positive.jsonl","node2vec-v1-ids.json","node2vec-v1.npy"):
        require(checksum(model/name)==artifacts[name],"Model drift")
    index = Index(model)
    graph = nx.Graph()
    for name in ("eligible.tsv","evidence.tsv"):
        graph.add_edges_from(line.split() for line in (model/name).read_text().splitlines())
    components = sorted(map(len,nx.connected_components(graph)),reverse=True)
    records = sorted(index.records)
    matrix = np.stack([index.vectors[k] for k in records])
    matrix /= np.maximum(np.linalg.norm(matrix,axis=1,keepdims=True),1e-12)
    scores, overlap, matches = [],[],0
    shared = Counter()
    base = arms["B5"]
    for row in base:
        op = row["anchor"]["operation"]
        require(op not in index.operations,"Unexpected in-domain endpoint")
        nodes = features(row)
        parts = [index.vectors[k] for k in nodes if k in index.vectors]
        if not parts:
            continue
        q = np.mean(parts,axis=0)
        sim = matrix @ (q/max(np.linalg.norm(q),1e-12))
        winner = records[int(np.argmax(sim))]
        scores.append(float(max(sim)))
        overlap.append(len(set(nodes)&index.links[winner]))
        shared.update(k for k,v in zip(("status","error","shape","fields"),nodes) if v in index.links[winner])
        c = row["candidate"]
        prior = index.records[winner]["candidate"]
        matches += bool(c and all(prior[k]==c[k] for k in ("action","changes")))
    report = dict(status="development only",methods=methods,control=summarize(control),
                  mock_candidates=sum(r.get("mock_candidates",0) for r in base),
                  control_differences=sum(a["calls"]!=b["calls"] for a,b in zip(base,control,strict=True)),
                  graph_only=rate(sum(b["win"] and not a["win"] for a,b in zip(arms["B0"],base,strict=True)),sum(r["eligible"] for r in base)),
                  experimental=probes(),trace=trace,control_digest=ctl,
                  escalated=Counter(r["template"] for r in base if r["invocations"]),
                  unresolved=Counter(r["template"] for r in base if r["eligible"] and not r["win"]),
                  graph=dict(nodes=len(graph),edges=graph.number_of_edges(),components=len(components),
                        largest=components[0],isolates=len(list(nx.isolates(graph))),records=len(records),
                        operations=len(index.operations),new_operations=len({r["anchor"]["operation"] for r in base}),
                        vector_coverage=rate(len(scores),len(base)),top1_recipe_matches=matches,
                        feature_overlap=np.bincount(overlap,minlength=5).tolist(),shared_features=shared,
                        cosine_percentiles=np.percentile(scores,[0,50,95,100]).tolist() if scores else [],
                        above={str(t):sum(x>=t for x in scores) for t in (.5,.7,.8,.9)}))
    path = dest/"diagnostics.json"
    blob = (json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
    if path.exists():
        require(path.read_bytes()==blob,"Diagnostic drift")
    else:
        with path.open("xb") as f:
            f.write(blob)
    print(checksum(path))


if __name__=="__main__":
    audit(*map(Path,sys.argv[1:]))
