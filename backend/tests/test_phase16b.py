"""Development-only guards. No dataset or persistent store required."""
import json

import networkx as nx
import numpy as np
import pytest

from app.evaluation.learning.audit import topology
from app.evaluation.learning.cases import cases, verified
from app.evaluation.learning.experiment import evidence, features
from app.evaluation.learning.retrieve import Index
from app.evaluation.learning.score import relevant
from app.evaluation.learning.train import Config, walks, fit, train

ANCHOR = dict(field="example_id", operation="op", family="local", contract="fixture")


def test_components():
    graph = nx.Graph()
    graph.add_nodes_from("abcd", kind="example")
    graph.add_edges_from([("a", "b"), ("b", "c")], relation="same")
    stats = topology(graph)
    assert stats["components"] == 2 and stats["isolates"] == 1 and stats["squared_degree"] == 6


def test_disjoint_and_unlabelled_queries():
    a, b = cases(ANCHOR, False), cases(ANCHOR, True)
    assert len({r["id"] for r in a+b}) == 40
    assert features(a[0]) == features(dict(a[0], target=None, expected="bad", result="success"))
    assert features(a[0]) == features(b[0]) and features(a[1]) != features(b[1])


def test_no_false_credit(tmp_path):
    row = cases(ANCHOR, False)[0]
    from app.evaluation.development.sources import key
    claims = [key(row["target"])]
    sent = [row["request"], row["target"]]
    assert verified(row, sent, "recovered", claims)
    assert not verified(row, sent, "recovered", claims * 2)
    assert not verified(row, sent, "accepted", claims)
    assert not verified(row, sent[:1], "recovered", claims)
    evidence(tmp_path, [dict(row, verified=False), dict(row, verified=True, split="probe")])
    assert not (tmp_path / "positive.jsonl").read_bytes()
    with pytest.raises(ValueError):
        evidence(tmp_path, [dict(row, calls=sent, result="recovered", receipts=[], verified=True)])


def test_walk_repeatability_and_real_fit():
    graph = {"a": ["b"], "b": ["a", "c"], "c": ["b"]}
    cfg = Config(walks=2, length=7, epochs=2)
    paths = list(walks(graph, cfg))
    assert paths == list(walks(graph, cfg)) and len(paths) == 6
    assert all(y in graph[x] for path in paths for x, y in zip(path, path[1:]))
    ids, matrix = fit(graph, cfg)
    assert ids == ["a", "b", "c"] and matrix.shape == (3, 128)
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1)
    with pytest.raises(ValueError):
        fit({"x": []}, cfg)


def test_changed_graph_stops_training(tmp_path):
    (tmp_path/"audit.json").write_text(json.dumps({"graph_version": "stale"}))
    (tmp_path/"eligible.tsv").write_text("a\\tb")
    with pytest.raises(ValueError, match="digest"):
        train(tmp_path, True, Config())


def test_retrieval_scope_and_edits():
    index = Index.__new__(Index)
    index.exact, index.operations, index.links, index.vectors = {}, {}, {}, {}
    row = cases(ANCHOR, True)[0]
    for mode in ("B1", "B2", "B3", "B4"):
        assert index.rank(mode, row) == []
    assert relevant(row, {"action": "parameter_rename", "changes": [
        {"field": "exampleId", "rename_to": "example_id"}]})
    assert not relevant(row, {"action": "parameter_rename", "changes": [
        {"field": "exampleId", "rename_to": "other"}]})
    assert not relevant(row, {"action": "retry_after", "changes": []})
