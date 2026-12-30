"""Validation boundaries using only synthetic fixtures."""
import json

import pytest

from app.evaluation.development.sources import tools, tool_tasks
from app.evaluation.learning.validation import tasks, fingerprints, timings


def sample():
    return dict(task_id="dev_1", split="dev", seed=1, domain="crud", difficulty="easy",
                toolset_id="local", budget={"steps": 2}, instruction="Update account ad123",
                success_criteria=[dict(op="equals", path="accounts.ad123.tier", value="plus")],
                tool_schemas=[dict(name="update", properties={"tier": {"type": "string"}})],
                fault_plan=[dict(trigger=dict(on_tool="update", on_nth_call=1), severity="hard",
                                 fault_type="timeout", payload={"timeout_ms": 100})])


def test_development_stays_closed(tmp_path):
    p = tmp_path/"fixture"
    p.write_text(json.dumps(sample()))
    assert next(tools(p))["reject"] == "not_development"
    assert next(tool_tasks(p, split="dev"))["family"] == "crud"
    with pytest.raises(ValueError):
        next(tool_tasks(tmp_path/"absent", split="other"))
    with pytest.raises(ValueError):
        next(tasks(tmp_path, "other"))


def test_digest_guard(tmp_path):
    (tmp_path/"dev.jsonl").write_text(json.dumps(sample()))
    with pytest.raises(ValueError, match="digest"):
        next(tasks(tmp_path, "dev"))


def test_different_ids_matching_intent():
    a = sample()
    b = dict(a, split="train", task_id="train_23", instruction="Update account at987",
             success_criteria=[dict(op="equals", path="accounts.at987.tier", value="basic")])
    x, y = [fingerprints(r, {"reject": "fixture"}) for r in (a, b)]
    assert x["raw"] != y["raw"] and x["content"] != y["content"]
    assert all(x[k] == y[k] for k in ("lexical", "semantic", "full_plan", "template"))
    b["budget"] = {"steps": 3}
    assert fingerprints(b, {"reject": "fixture"})["template"] != x["template"]


def test_no_empty_percentiles():
    assert timings([]) is None
    assert timings(list(range(1,101))) == [50,95,99]
