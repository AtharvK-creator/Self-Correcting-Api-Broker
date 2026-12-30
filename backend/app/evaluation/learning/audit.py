"""Build an allowlisted structural graph. No labels, mock replies or reserved content."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import re

import networkx as nx

from app.evaluation.development.sources import key, encode, FILES, name, tools
from app.evaluation.development.pipeline import hashes
from app.evaluation.development.verify import verify


def read(file):
    with file.open(encoding="utf8") as stream:
        for line in stream:
            yield json.loads(line)


def write(path, obj):
    path.write_text(encode(obj) + "\n", encoding="utf8")


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def variants(folder, development, output):
    groups = defaultdict(Counter)
    plans = defaultdict(set)
    detail = {}
    budget = Counter()
    path = folder / FILES["tools"]
    for row, src in zip(tools(path), read(path), strict=True):
        if row.get("reject"):
            continue
        token = key(["tools", row["family"], row["version"], row["payload"]])
        if token not in development:
            raise ValueError("Unexpected training projection")
        # Do not promote values, account identifiers, instructions or free text.
        criteria = [name(c["op"]) for c in src["success_criteria"]]
        payloads = []
        for fault in src["fault_plan"]:
            p = fault["payload"]
            payloads.append({k: p[k] for k in ("timeout_ms", "retry_after_ms", "after_n_calls", "deny")
                             if type(p.get(k)) in (int, bool)})
            if "rename_args" in p:
                payloads[-1]["rename_args"] = {name(k): name(v) for k, v in p["rename_args"].items()}
            for k in ("drift_visibility", "required_role", "code"):
                if k in p:
                    payloads[-1][k] = name(p[k])
        limits = {k: v for k, v in src["budget"].items() if type(v) is int}
        signature = dict(parent=token, limits=limits, faults=payloads, criterion_ops=criteria)
        variant = key(signature)
        groups[token][variant] += 1
        plans[token].add(key([src["budget"], src["fault_plan"]]))
        detail[variant] = signature
        budget[key(limits)] += 1
    with (output / "variants.jsonl").open("w", encoding="utf8") as f:
        for token, items in groups.items():
            for variant, count in items.items():
                f.write(encode(dict(**detail[variant], count=count, trusted=False)) + "\n")
    return dict(parents=len(groups), occurrences=budget.total(), variants=len(detail), budgets=len(budget),
                multiple_plans=sum(len(p) > 1 for p in plans.values()),
                multiple_contexts=sum(len(p) > 1 for p in groups.values()))


def topology(graph):
    components = sorted(map(len, nx.connected_components(graph)), reverse=True)
    degree = Counter(dict(graph.degree).values())
    return dict(nodes=len(graph), edges=graph.number_of_edges(), components=len(components),
                largest=components[:10], isolates=degree[0], degree_histogram=degree,
                max_degree=max(degree), squared_degree=sum(k*k*v for k, v in degree.items()),
                kinds=Counter(nx.get_node_attributes(graph, "kind").values()),
                relations=Counter(nx.get_edge_attributes(graph, "relation").values()))


def audit(source, folder, output):
    output.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((source / "manifest.json").read_text())
    if hashes(folder) != manifest["inputs"]:
        raise ValueError("Source digest mismatch")
    stats = dict(verified=verify(source), artifacts={p.name: checksum(p) for p in source.iterdir() if p.is_file()})
    dev = {r["id"]: r for r in read(source / "development.jsonl")}
    excluded = {}
    for token, r in dev.items():
        p = r["payload"]
        if r["category"] == "schema" and p["resources"]:
            excluded[token] = "external_resource"
        if r["category"] == "dependency" and p["arity"] != len(p["fields"]):
            excluded[token] = "arity"
    write(output / "quarantine.json", excluded)
    stats["quarantine"] = Counter(excluded.values())
    stats["variants"] = variants(folder, dev, output)
    G = nx.Graph()
    remove = set()
    for n in read(source / "nodes.jsonl"):
        G.add_node(n["id"], kind=n["kind"])
        if n["kind"] in {"schema", "dependency"} and n["value"] in excluded:
            remove.add(n["id"])
    duplicates = 0
    for e in read(source / "edges.jsonl"):
        u, v = e["source"], e["target"]
        if G.has_edge(u, v):
            if G[u][v]["relation"] != e["relation"]:
                raise ValueError("Parallel relation")
            duplicates += 1
        G.add_edge(u, v, relation=e["relation"])
    stats.update(raw=topology(G), duplicates=duplicates)
    G.remove_nodes_from(remove)
    G.remove_nodes_from(list(nx.isolates(G)))
    stats["eligible"] = topology(G)
    with (output / "eligible.tsv").open("w", encoding="ascii") as f:
        for u, v in G.edges:
            f.write(u + "\t" + v + "\n")
    stats["graph_version"] = checksum(output / "eligible.tsv")
    selected = {}
    used = set()
    for op in read(source / "operations.jsonl"):
        parent = dev[op["parent"]]
        family = parent["family"]
        if family in selected or family in set(manifest.get("reserved_families", [])):
            continue
        for field in op["parameters"]:
            if (len(field) == 4 and field[2] == "integer" and re.fullmatch("[a-z]{2,16}_[a-z]{2,16}", field[0])
                    and field[0] not in used):
                selected[family] = dict(family=family, field=field[0], operation=op["id"], contract=parent["id"])
                used.add(field[0])
                break
    write(output / "anchors.json", list(selected.values()))
    stats["anchors"] = len(selected)
    if hashes(folder) != manifest["inputs"]:
        raise ValueError("Input changed")
    write(output / "audit.json", stats)


if __name__ == "__main__":
    import sys
    audit(*map(Path, sys.argv[1:]))
