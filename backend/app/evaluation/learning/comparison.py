"""Development-only scoring. Never call execution or consult results to judge recipe relevance."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import sys
import json

import numpy as np

from .audit import checksum, read, write
from .cases import verified
from .experiment import features
from .expansion import examples, fusion
from .retrieve import Index
from .score import pct, relevant


def match(row, candidate):
    if not row["expected"] or not candidate:
        return False
    if row["expected"] != "contract_transform":
        return relevant(row, candidate)
    op, *path = row["recipe"]
    return (candidate["action"] == row["expected"]
            and candidate["changes"] == [dict(op=op, path=path, location="body")])


def retrieval(row, memory):
    # B5 scores the historical list before combining with the deterministic finalist.
    candidates = ([row["candidate"]] if row["arm"] == "B0" else
                  [memory[i]["candidate"] for i in row["ranking"]])
    return next((i for i, c in enumerate(candidates, 1) if match(row, c)), 0)


def counts(r, memory):
    rank = retrieval(r, memory)
    positive = bool(r["expected"])
    used = bool(r["reused"])
    win = verified(r, r["calls"], r["result"], r["receipts"])
    second = r["attempts"] == 2
    if (win != r["verified"] or not 1 <= len(r["calls"]) == r["attempts"] <= 2
            or r["calls"][0] != r["request"] or (win and not match(r, r["candidate"]))):
        raise ValueError("Execution evidence mismatch")
    if r["fault"] and second:
        f = r["anchor"]["field"]
        if r["corrected"] != {f: 7231, "note": r["request"]["note"]}:
            raise ValueError("Unexpected negative correction")
    if used and (not second or r["reused"] not in r["ranking"]):
        raise ValueError("Invalid history use")
    return Counter(n=1, positive=int(positive), negative=int(not positive), wins=int(win),
                   attempts=r["attempts"], corrections=int(second), unsafe=int(r["unsafe"]),
                   abstain=int(not positive and not second), reused=int(used),
                   false=int(used and not win), llm=int(r["llm"]), rr=1/rank if rank else 0,
                   hit1=int(rank == 1), hit5=int(0 < rank <= 5), hit10=int(0 < rank <= 10),
                   fallback_win=int(win and not used), rank_miss_win=int(win and rank != 1))


RATES = dict(success=("wins", "positive"), precision=("wins", "corrections"),
             false_transfer=("false", "reused"), abstention=("abstain", "negative"),
             unsafe_rate=("unsafe", "corrections"), reuse=("reused", "n"), escalation=("llm", "n"),
             recall1=("hit1", "positive"), recall5=("hit5", "positive"),
             recall10=("hit10", "positive"), mrr=("rr", "positive"))


def draws(families):
    n = len(families)
    return np.random.default_rng(42).integers(n, size=(2000, n))


def summary(rows, memory):
    groups, categories = defaultdict(Counter), defaultdict(Counter)
    total = Counter()
    for r in rows:
        c = counts(r, memory)
        total.update(c)
        groups[r["anchor"]["family"]].update(c)
        categories[r["category"]].update(c)
    families = sorted(groups)
    sample = draws(families)
    estimates = {}
    for label, (x, y) in RATES.items():
        if not total[y]:
            estimates[label] = None
            continue
        a, b = [np.array([groups[f][k] for f in families])[sample].sum(axis=1) for k in (x, y)]
        estimates[label] = [total[x]/total[y], *np.quantile(a[b>0]/b[b>0], [.025, .975]).tolist()]
    times, intervals = {}, {}
    for k in ("broker_ms", "lookup_us"):
        times[k] = [pct([r[k] for r in rows], p) for p in (50, 95)]
        values = np.array([[r[k] for r in rows if r["anchor"]["family"] == f] for f in families])
        samples = values[sample].reshape(len(sample), -1)
        latencies = np.quantile(samples, [.5, .95], axis=1, method="inverted_cdf")
        intervals[k] = np.quantile(latencies, [.025, .975], axis=1).T.tolist()
    return dict(counts=total, categories=categories, rates=estimates, families=len(groups),
                latency_intervals=intervals, **times)


def paired(left, right):
    if left.keys() != right.keys():
        raise ValueError("Unpaired observations")
    pair = Counter()
    differences = defaultdict(list)
    for i, r in left.items():
        z = right[i]
        if r["request"] != z["request"] or r["target"] != z["target"]:
            raise ValueError("Changed request or oracle")
        if r["expected"]:
            x, y = r["verified"], z["verified"]
            pair["both" if x and y else "left" if x else "right" if y else "neither"] += 1
            differences[r["anchor"]["family"]].append(int(y)-int(x))
        else:
            pair[f"negative_attempts_{r['attempts']}_{z['attempts']}"] += 1
    deltas = np.array([np.mean(differences[f]) for f in sorted(differences)])
    return dict(counts=pair, delta_interval=np.quantile(deltas[draws(deltas)].mean(axis=1), [.025,.975]).tolist())


def compare(rows, memory, arms):
    data = {arm: {r["id"]: r for r in rows if r["arm"] == arm} for arm in arms}
    if sum(map(len, data.values())) != len(rows) or not all(data.values()):
        raise ValueError("Missing arm or duplicate")
    return dict(methods={k: summary(list(v.values()), memory) for k,v in data.items()},
                pairs={a+"-"+b: paired(data[a], data[b]) for a,b in combinations(data, 2)})


def neighborhoods(root, old, rows):
    results = {}
    for label, path in (("baseline", old), ("local", root/"local"), ("outward", root/"outward")):
        index = Index(path)
        stats = Counter()
        for r in rows:
            if r["arm"] != "B3" or not r["expected"]:
                continue
            order = index.rank("B3", r)
            if label == "baseline" and order != r["ranking"]:
                raise ValueError("Baseline order changed")
            rank = retrieval(dict(r, ranking=order), index.records)
            stats.update(n=1, top=int(rank==1), top5=int(0<rank<=5), top10=int(0<rank<=10),
                         rr=1/rank if rank else 0)
            if rank != 1:
                stats["miss_"+r["category"]] += 1
            if label == "baseline":
                obs = features(r)
                for i, name in enumerate(["status", "error", "shape", "fields", "all"]):
                    order2 = sorted(order, key=lambda k: (-sum(x in index.links[k] for j,x in enumerate(obs)
                                                               if j != i), k))
                    stats["without_"+name if i < 4 else "structural"] += int(match(r, index.records[order2[0]]["candidate"]))
        results[label] = stats
    return results


def verify_inputs(root, index, rows):
    anchors = json.loads((root/"anchors.json").read_text())
    if len({a["family"] for a in anchors[:45]}) != 45:
        raise ValueError("Overlapping families")
    for probe in (False, True):
        selected = anchors[:25] + [dict(a, fresh=True) for a in anchors[25:45 if probe else 35]]
        expected = {r["id"]: r for a in selected for r in examples(a, probe)}
        observed = rows if probe else list(read(root/"discovery.jsonl"))
        if set(expected) != {r["id"] for r in observed}:
            raise ValueError("Template coverage")
        for r in observed:
            if any(r[k] != v for k, v in expected[r["id"]].items()):
                raise ValueError("Oracle changed")
            if not probe:
                if (verified(r, r["calls"], r["result"], r["receipts"]) != r["verified"]
                        or (r["verified"] and index.records.get(r["id"]) != r)
                        or r["unsafe"] or not 1 <= len(r["calls"]) == r["attempts"] <= 2):
                    raise ValueError("Bad discovery receipt")
                continue
            arm = r["arm"]
            order = (fusion(index, r)[0] if arm == "B5" else
                     [] if arm == "B0" else index.rank(arm, r))
            if order != r["ranking"]:
                raise ValueError("Ranking replay mismatch")


def report(root):
    old = root.parent/"phase16b"
    for line in (old/"SHA256SUMS").read_text().splitlines():
        h, file = line.split()
        if checksum(old/file) != h:
            raise ValueError("Baseline changed")
    baseline = list(read(old/"probe.jsonl"))
    past = {r["id"]: r for r in read(old/"positive.jsonl")}
    arms = ["B"+str(i) for i in range(6)]
    before = compare(baseline, past, arms[:-1])
    graph = neighborhoods(root, old, baseline)
    write(root/"diagnosis.json", dict(before=before, graph=graph))
    if not (root/"probe.jsonl").exists():
        return
    index = Index(root)
    rows = list(read(root/"probe.jsonl"))
    verify_inputs(root, index, rows)
    discovery = {r["id"] for r in read(root/"discovery.jsonl")}
    if (len(discovery) != 550 or len(rows) != 4920 or not index.records.keys() <= discovery
            or any(r["id"] in discovery or r["id"] in index.vectors for r in rows)):
        raise ValueError("Invalid partition")
    results = {}
    for suite, n in [("original", 500), ("fresh", 320)]:
        subset = [r for r in rows if r["suite"] == suite]
        if len(subset) != n*len(arms):
            raise ValueError("Incomplete suite")
        results[suite] = compare(subset, index.records, arms)
        if suite == "original":
            results["before_after"] = {a: paired(*[{r["id"]: r for r in source if r["arm"] == a}
                                                   for source in (baseline, subset)]) for a in arms[:-1]}
        else:
            for warm in (True, False):
                segment = [r for r in subset if (r["anchor"]["operation"] in index.operations) == warm]
                results["warm" if warm else "cold"] = compare(segment, index.records, arms)
    write(root/"comparison.json", results)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
