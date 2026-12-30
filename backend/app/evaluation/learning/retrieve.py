"""Offline, endpoint-local retrieval. Candidate IDs never cross operation boundaries."""
from collections import defaultdict
import json

import numpy as np

from .audit import checksum, read
from .cases import verified
from .experiment import features
from app.evaluation.development.sources import key


class Index:
    def __init__(self, folder):
        version = json.loads((folder / "node2vec-v1.json").read_text())
        if (version["graph"] != checksum(folder / "eligible.tsv")
                or version["model"] != checksum(folder / "node2vec-v1.npy")
                or version["evidence"] != checksum(folder / "evidence.tsv")):
            raise ValueError("Model/graph mismatch")
        self.records = {}
        self.operations = defaultdict(list)
        self.exact = defaultdict(list)
        self.links = defaultdict(set)
        for line in (folder / "evidence.tsv").read_text().splitlines():
            source, node = line.split()
            self.links[source].add(node)
        for r in read(folder / "positive.jsonl"):
            if (not r["verified"] or r["split"] != "discovery" or r["unsafe"]
                    or r["id"] in self.records or not r["candidate"]["passed"]
                    or r["candidate"]["action"] != r["expected"]
                    or not verified(r, r["calls"], r["result"], r["receipts"])):
                raise ValueError("Invalid memory entry")
            op = r["anchor"]["operation"]
            if self.links[r["id"]] != {key(["operation", op]), *features(r)}:
                raise ValueError("Inconsistent graph")
            self.operations[op].append(r["id"])
            self.exact[op, tuple(features(r))].append(r["id"])
            self.records[r["id"]] = r
        ids = json.loads((folder / "node2vec-v1-ids.json").read_text())
        vectors = np.load(folder / "node2vec-v1.npy", allow_pickle=False)
        nodes = {v for line in (folder / "eligible.tsv").read_text().splitlines() for v in line.split()}
        nodes.update(self.links)
        for links in self.links.values():
            nodes.update(links)
        if (self.links.keys() != self.records.keys() or ids != sorted(nodes)
                or vectors.shape != (len(ids), version["config"]["dimensions"])):
            raise ValueError("Incomplete or misaligned index")
        self.vectors = dict(zip(ids, vectors, strict=True))

    def rank(self, arm, row):
        op = row["anchor"]["operation"]
        observed = features(row)
        exact = self.exact.get((op, tuple(observed)), [])
        if arm == "B1":
            return sorted(exact)
        ids = self.operations.get(op, [])
        graph = {}
        cosine = {}
        if arm in ("B2", "B4"):
            for item in ids:
                graph[item] = sum(node in self.links[item] for node in observed)
        if arm in ("B3", "B4"):
            nodes = [key(["operation", op]), *observed]
            vectors = [self.vectors[k] for k in nodes if k in self.vectors]
            if not vectors:
                return []
            q = np.mean(vectors, axis=0)
            q /= max(float(np.linalg.norm(q)), 1e-12)
            cosine = {k: float(q @ self.vectors[k]) for k in ids}
        if arm == "B2":
            return sorted(ids, key=lambda k: (-graph[k], k))
        if arm == "B3":
            return sorted(ids, key=lambda k: (-cosine[k], k))
        if arm == "B4":
            return sorted(ids, key=lambda k: (k not in exact, -graph[k], -cosine[k], k))
        raise ValueError("Undefined arm")
