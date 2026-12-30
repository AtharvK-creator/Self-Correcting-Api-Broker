"""Verify an offline compilation, including lineage, partitions and graph references."""
from collections import Counter
import json
from pathlib import Path
import sys

from .mock import replay
from .sources import key


def require(ok, label):
    if not ok:
        raise ValueError(label)


def verify(root):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))

    def rows(label):
        with (root / (label + ".jsonl")).open(encoding="utf8") as src:
            for line in src:
                require(len(line.rstrip()) <= 65536, "Row too large")
                yield json.loads(line)

    dev = {}
    for row in rows("development"):
        require(row["partition"] == "development" and row["trusted"] is False
                and row["verified_recovery"] is False, "Trust or split violation")
        token = key([row["source"], row["family"], row["version"], row["payload"]])
        require(token == row["id"] == row["exact"] and token not in dev, "Record identity")
        dev[token] = row
    blocked = set()
    near = {r["near"] for r in dev.values()}
    families = {r["family"] for r in dev.values()}
    for row in rows("reserved"):
        require(row["id"] not in dev and row["id"] not in blocked, "Reserved identity")
        blocked.add(row["id"])
        if row["partition"] == "reserved_family":
            require(row["family"] not in families, "Reserved family")
        if row["partition"] != "quarantine_overlap":
            require(row["near"] not in near, "Structural overlap")
    require(not any(manifest["leakage"].values()), "Compiler split checks")
    require({r["id"] for r in rows("lineage")} == set(dev) | blocked, "Lineage coverage")
    require({r["id"] for r in rows("features")} == set(dev), "Feature coverage")
    ops = Counter()
    for op in rows("operations"):
        require(op["parent"] in dev, "Foreign operation")
        ops[op["parent"]] += 1
    require(ops == {k: v["payload"]["operations"] for k, v in dev.items()
                    if v["category"] == "contract"}, "Operation coverage")
    nodes = set()
    for node in rows("nodes"):
        require(node["trusted"] is False and node["id"] == key([node["kind"], node["value"]]), "Node identity")
        if node["kind"] in manifest["development_categories"]:
            require(node["value"] in dev, "Nondevelopment node")
        nodes.add(node["id"])
    require(len(nodes) == sum(manifest["nodes"].values()), "Node count")
    edges = Counter()
    for edge in rows("edges"):
        require(edge["source"] in nodes and edge["target"] in nodes, "Dangling edge")
        edges[edge["relation"]] += 1
    require(edges == manifest["edges"] and "RESOLVED_BY" not in edges, "Edge coverage")
    replays = Counter()
    for scenario in rows("derived"):
        require(scenario["id"].removeprefix("derived-") in dev, "Foreign replay")
        replays[str(replay(scenario))] += 1
    require(replays == manifest["synthetic_replays"], "Replay results")
    return dict(development=len(dev), excluded=len(blocked), operations=ops.total(),
                nodes=len(nodes), edges=edges.total(), replays=replays.total())


if __name__ == "__main__":
    print(verify(Path(sys.argv[1])))
