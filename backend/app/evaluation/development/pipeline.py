"""Offline compilation into a new, private output directory. No ORM, provider or broker imports."""
from collections import Counter, defaultdict
from contextlib import ExitStack
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.evaluation.scenarios import ingest_batches
from .mock import derive, replay
from .sources import ADAPTERS, FILES, encode, key

# Fixed before evaluation. None of these provider families is represented in IDEA.
UNSEEN = {"adyen.com", "sportsdata.io", "codat.io", "amadeus.com", "apideck.com", "deutschebahn.com"}


def hashes(folder):
    result = {}
    for source, file in FILES.items():
        with (folder / file).open("rb") as raw:
            result[source] = hashlib.file_digest(raw, "sha256").hexdigest()
    return result


def line(handle, record):
    data = encode(record)
    if len(data) > 65536:
        raise ValueError("Output exceeds row limit")
    handle.write(data + "\n")


def partitions(items):
    """Reserve a whole provider or a full service version. Purge overlapping structural clusters."""
    versions = defaultdict(set)
    for r in items:
        if r["category"] == "contract" and r["family"] not in UNSEEN:
            versions[r["payload"]["service"]].add(r["version"])
    reserved = {s: sorted(v)[-1] for s, v in versions.items() if len(v) > 1}
    signatures = set()
    for r in items:
        if r["family"] in UNSEEN:
            r["partition"] = "reserved_family"
        elif r["category"] == "contract" and reserved.get(r["payload"]["service"]) == r["version"]:
            r["partition"] = "reserved_version"
        else:
            r["partition"] = "development"
            continue
        signatures.add(r["near"])
    for r in items:
        if r["partition"] == "development" and r["near"] in signatures:
            r["partition"] = "quarantine_overlap"


def leakage(items):
    def groups(part, field):
        return {field(r) for r in items if r["partition"] == part}

    def overlap(field, partitions):
        return len(groups("development", field) & set().union(*(groups(p, field) for p in partitions)))

    both = ["reserved_family", "reserved_version"]
    return dict(families=overlap(lambda r: r["family"], both[:1]),
                service_versions=overlap(lambda r: (r["payload"].get("service"), r["version"]), both),
                exact=overlap(lambda r: r["exact"], both), near=overlap(lambda r: r["near"], both))


class Graph:
    def __init__(self, nodes, edges):
        self.nodes, self.edges = nodes, edges
        self.seen = set()
        self.types, self.relations = Counter(), Counter()

    def node(self, kind, value):
        token = key([kind, value])
        if token not in self.seen:
            self.seen.add(token)
            line(self.nodes, dict(id=token, kind=kind, value=value, trusted=False))
            self.types[kind] += 1
        return token

    def edge(self, source, rel, target):
        line(self.edges, dict(source=source, relation=rel, target=target))
        self.relations[rel] += 1

    def record(self, r):
        entity = self.node(r["category"], r["id"])
        self.edge(entity, "IN_FAMILY", self.node("family", r["family"]))
        p = r["payload"]
        if r["category"] == "contract":
            self.edge(entity, "VERSION_OF", self.node("service", p["service"]))
        elif r["category"] == "dependency":
            self.edge(entity, "HAS_RELATION", self.node("dependency_type", p["dependency"]))
            for field in sorted(set(p["fields"])):
                self.edge(entity, "INVOLVES", self.node("parameter", [r["family"], p["route"], field]))
        elif r["category"] == "schema":
            self.edge(entity, "EXAMPLE_OF", self.node("schema_shape", p["schema_id"]))
        elif r["category"] == "failure":
            for fault in p["faults"]:
                target = self.node("fault", [r["family"], fault["tool"], fault["kind"], fault["call"]])
                self.edge(entity, "PLANNED_FAULT", target)


def build(folder, output, batch=250):
    if not 1 <= batch <= 500:
        raise ValueError("Invalid batch size")
    prior = hashes(folder)
    output.mkdir(parents=True, exist_ok=False)
    stats = {s: Counter() for s in FILES}
    families = defaultdict(Counter)
    reasons = defaultdict(Counter)
    items, seen, raw_seen, near = [], {}, set(), set()
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(TemporaryDirectory(dir=output)))
        stage = stack.enter_context((tmp / "operations").open("w+b"))
        offsets = {}

        def file(label):
            return stack.enter_context((output / (label + ".jsonl")).open("x", encoding="utf8"))

        audit, provenance = file("rejected"), file("lineage")
        for source, adapter in ADAPTERS.items():
            count = stats[source]
            for r in adapter(folder / FILES[source]):
                count["inspected"] += 1
                if "reject" in r:
                    count["rejected"] += 1
                    reasons[source][r["reject"]] += 1
                    line(audit, dict(source=source, **r))
                    continue
                raw = r.pop("raw")
                if raw in raw_seen:
                    count["raw_duplicates"] += 1
                raw_seen.add(raw)
                exact = key([source, r["family"], r["version"], r["payload"]])
                line(provenance, dict(id=exact, source=source, at=r["at"], raw=raw))
                if exact in seen:
                    count["projection_duplicates"] += 1
                    continue
                if r["near"] in near:
                    count["near_additional"] += 1
                near.add(r["near"])
                seen[exact] = r["near"]
                ops = r.pop("operations", [])
                if ops:
                    offsets[exact] = stage.tell()
                    for op in ops:
                        stage.write(encode(op).encode() + b"\n")
                r.update(id=exact, source=source, exact=exact, artifact=prior[source], trusted=False,
                         verified_recovery=False, origin="source_projection")
                items.append(r)
                count["accepted"] += 1

        partitions(items)
        leaks = leakage(items)
        if any(leaks.values()):
            raise ValueError("Overlapping development and reserved data")
        graph = Graph(file("nodes"), file("edges"))
        dev, reserved, ops, context = file("development"), file("reserved"), file("operations"), file("features")
        categories, faults, replayed, quality = Counter(), Counter(), Counter(), Counter()
        for r in items:
            part, p = r["partition"], r["payload"]
            stats[r["source"]][part] += 1
            families[r["family"]][part] += 1
            if r["category"] == "contract" and not p["license_declared"]:
                quality["missing_contract_license"] += 1
            if r["category"] == "dependency" and p["arity"] != len(p["fields"]):
                quality["dependency_arity_unresolved"] += 1
            if r["category"] == "schema" and p["resources"]:
                quality["external_schema_resources_unresolved"] += 1
            if part != "development":
                # Do not publish reserved content to graph or replay. Keep a manifest for later reconstruction.
                line(reserved, {k: r[k] for k in ("id", "source", "artifact", "at", "family", "version", "near", "partition")})
                continue
            line(dev, r)
            categories[r["category"]] += 1
            graph.record(r)
            faults.update(f["kind"] for f in p.get("faults", []))
            line(context, dict(id=r["id"], category=r["category"], family=r["family"],
                               method=p.get("method"), operations=p.get("operations"), arity=p.get("arity"),
                               instance_type=p.get("instance_type"), keywords=p.get("keywords"),
                               fault_types=[f["kind"] for f in p.get("faults", [])]))
            if r["category"] == "contract":
                stage.seek(offsets[r["id"]])
                for i in range(p["operations"]):
                    oid = key([r["id"], i])
                    line(ops, dict(id=oid, parent=r["id"], **json.loads(stage.readline())))
                    graph.edge(graph.node("contract", r["id"]), "DECLARES", graph.node("operation", oid))

        derived = file("derived")
        generated = (scenario for r in items if (scenario := derive(r)) is not None)
        for chunk in ingest_batches(generated, size=batch):
            for scenario in chunk:
                data = scenario.model_dump(mode="json")
                replayed[str(replay(data))] += 1
                line(derived, data)
        if hashes(folder) != prior:
            raise ValueError("Input changed during ingestion")
        result = dict(inputs=prior, records=stats, rejected=reasons, development_categories=categories,
                      verified_recoveries=0, missing_recovery_truth=len(items), quality=quality,
                      leakage=leaks, faults=faults, families=families, nodes=graph.types,
                      edges=graph.relations, synthetic_replays=replayed, batch=batch)
    (output / "manifest.json").write_text(json.dumps(result, sort_keys=True, indent=2), encoding="utf8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch", type=int, default=250)
    args = parser.parse_args()
    report = build(args.folder, args.output, args.batch)
    print(encode({k: v for k, v in report.items() if k not in ("inputs", "families")}))
