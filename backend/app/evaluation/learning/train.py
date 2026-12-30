"""Offline Node2Vec with exact second-order rejection sampling and skip-gram negative sampling."""
import argparse
from collections import defaultdict
from dataclasses import dataclass, asdict
import json
import os
from pathlib import Path
import random
import time

import numpy as np

from .audit import checksum, write


@dataclass(frozen=True)
class Config:
    seed: int = 42
    dimensions: int = 128
    walks: int = 4
    length: int = 12
    window: int = 4
    epochs: int = 3
    workers: int = 1
    p: float = 1.0
    q: float = 1.5


def walks(adj, config):
    rng = random.Random(config.seed)
    order = list(adj)
    lookup = {u: set(vs) for u, vs in adj.items()}
    ceiling = max(1/config.p, 1, 1/config.q)
    for _ in range(config.walks):
        rng.shuffle(order)
        for node in order:
            path = [node]
            while len(path) < config.length:
                other = rng.choice(adj[path[-1]])
                if len(path) > 1:
                    previous = path[-2]
                    weight = (1/config.p if other == previous else
                              1 if other in lookup[previous] else 1/config.q)
                    if rng.random() * ceiling > weight:
                        continue
                path.append(other)
            yield path


def fit(adj, config):
    from gensim.models import Word2Vec
    if not adj or not all(adj.values()) or min(config.p, config.q) <= 0:
        raise ValueError("Connected evidence required")
    corpus = list(walks(adj, config))
    model = Word2Vec(sentences=corpus, sg=1, negative=5, min_count=1, sample=0,
                     vector_size=config.dimensions, window=config.window, epochs=config.epochs,
                     workers=config.workers, seed=config.seed)
    ids = sorted(adj)
    if set(model.wv.key_to_index) != set(ids) or not model.train_count:
        raise ValueError("Incomplete training")
    vectors = np.stack([model.wv.get_vector(k, norm=True) for k in ids])
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5):
        raise ValueError("Invalid model")
    return ids, vectors


def train(folder, pilot, cfg):
    import gensim
    start, cpu = time.perf_counter(), time.process_time()
    audit = json.loads((folder / "audit.json").read_text())
    graph = folder / "eligible.tsv"
    if checksum(graph) != audit["graph_version"]:
        raise ValueError("Audit digest mismatch")
    import resource  # Peak RSS measured on the Linux training host.
    if not pilot:
        previous = json.loads((folder / "pilot.json").read_text())
        if previous["graph"] != audit["graph_version"] or previous["coverage"] != previous["nodes"]:
            raise ValueError("Missing successful pilot")
    if not pilot:
        from .audit import read
        from .cases import verified
        from .experiment import features
        from app.evaluation.development.sources import key
        expected = []
        nodes = {v for line in graph.read_text().splitlines() for v in line.split()}
        seen = set()
        for row in read(folder / "positive.jsonl"):
            op = key(["operation", row["anchor"]["operation"]])
            if (row["split"] != "discovery" or not row["verified"] or row["id"] in seen
                    or op not in nodes or not verified(row, row["calls"], row["result"], row["receipts"])
                    or row["candidate"]["action"] != row["expected"] or row["unsafe"]):
                raise ValueError("Non-development or unverified evidence")
            seen.add(row["id"])
            expected.extend(row["id"] + "\t" + k for k in [op, *features(row)])
        if not expected or (folder/"evidence.tsv").read_text().splitlines() != expected:
            raise ValueError("Evidence graph mismatch")
    adj = defaultdict(list)
    files = [graph] if pilot else [graph, folder / "evidence.tsv"]
    for source in files:
        with source.open() as stream:
            for index, line in enumerate(stream):
                if pilot and index >= 3000:
                    break
                a, b = line.strip().split()
                adj[a].append(b)
                adj[b].append(a)
    ids, vectors = fit(adj, cfg)
    label = "pilot" if pilot else "node2vec-v1"
    dest = folder / (label + ".npy")
    np.save(dest, vectors, allow_pickle=False)
    write(folder / (label + "-ids.json"), ids)
    report = dict(config=asdict(cfg), graph=audit["graph_version"], gensim=gensim.__version__,
                  evidence=None if pilot else checksum(files[-1]), model=checksum(dest),
                  seconds=time.perf_counter()-start, cpu_seconds=time.process_time()-cpu,
                  peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  nodes=len(adj), edges=sum(map(len, adj.values()))//2, coverage=len(ids),
                  bytes=dest.stat().st_size)
    write(folder / (label + ".json"), report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pilot", action="store_true")
    for field, default in asdict(Config()).items():
        parser.add_argument("--" + field, type=type(default), default=default)
    options = vars(parser.parse_args())
    folder, pilot = options.pop("folder"), options.pop("pilot")
    if not 1 <= options["workers"] <= min(4, os.cpu_count() or 1):
        raise ValueError("Worker budget")
    train(folder, pilot, Config(**options))
