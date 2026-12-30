"""Offline ingestion invariants, with no external fixtures or persisted application state."""
import json
from zipfile import ZipFile

import pytest

from app.evaluation.development.mock import derive, replay
from app.evaluation.development.pipeline import leakage, partitions
from app.evaluation.development.sources import MAX_MEMBER, directory, idea, member, schema, tools
from app.evaluation.scenarios import ingest_batches


def test_schema_labels_and_mock(tmp_path):
    file = tmp_path / "schema.zip"
    with ZipFile(file, "w") as z:
        z.writestr("repo/validation/tests/type.json", json.dumps({"tests": [
            {"schema": {"type": "integer"}, "tests": [
                {"data": True, "valid": False}, {"data": "private@example.com", "valid": False},
                {"data": 1.0, "valid": True}, {"data": None}]}]}))
        z.writestr("repo/annotations/tests/format.json", '{"suite":[{"tests":[{}]}]}')
        z.writestr("repo/holdout/skip.json", "must never parse")
    a, b, c, missing, annotation = schema(file)
    assert "private@" not in str(b) and "reject" in missing and "reject" in annotation
    scenario = derive(dict(a, id="a", partition="development"))
    assert replay(scenario) == 422
    assert replay(derive(dict(c, id="c", partition="development"))) == 200
    assert derive(dict(b, id="b", partition="reserved_family")) is None
    for changes in (dict(path="/external"), dict(expected="success"), dict(split="holdout"),
                    dict(corrected={}, second={"status": 200})):
        with pytest.raises(ValueError):
            replay(dict(scenario, **changes))
    with pytest.raises(ValueError, match="across"):
        list(ingest_batches([scenario, scenario], size=1))
    for size in [0, 501]:
        with pytest.raises(ValueError):
            list(ingest_batches([], size=size))


def test_tool_redaction_and_limit(tmp_path):
    source = tmp_path / "train.jsonl"
    fault = dict(fault_type="timeout", severity="soft", trigger=dict(on_tool="search", on_nth_call=1),
                 payload={"message": "CANARY"})
    task = dict(domain="retrieval", toolset_id="retrieval_v1", split="train", task_id="CANARY",
                instruction="CANARY", difficulty="easy", fault_plan=[fault],
                tool_schemas=[{"name": "search", "properties": {"api_token": "CANARY"}}])
    source.write_text("x"*70000 + "\n" + "\n".join(json.dumps(t) for t in
                      (task, dict(task, split="invalid"), dict(task, fault_plan=[]))))
    large, accepted, wrong, empty = tools(source)
    assert all("reject" in x for x in (large, wrong, empty))
    assert "CANARY" not in str(accepted) and "api_token" not in str(accepted)
    assert replay(derive(dict(accepted, partition="development", id="x"))) == "timeout"


def test_directory_projection_and_archives(tmp_path):
    file = tmp_path / "dir.zip"
    doc = {"openapi": "3.0.1", "info": {"version": "1", "description": "CANARY"},
           "paths": {"/CANARY": {"get": {"parameters": [{"name": "password", "in": "query"}],
                                          "responses": {"200": {}}}}}}
    with ZipFile(file, "w") as z:
        z.writestr("repo/APIs/a.org/1/openapi.yaml", json.dumps(doc))
        z.writestr("repo/APIs/a.org/2/openapi.yaml", "x" * (MAX_MEMBER+1))
        z.writestr("repo/APIs/a.org/3/swagger.yaml", "swagger: 2.0\nswagger: 2.0")
        z.writestr("../untrusted", "invalid")
    valid, large, invalid = directory(file)
    assert "CANARY" not in str(valid) and "password" not in str(valid)
    assert valid["operations"][0]["responses"] == ["200"]
    assert large["reject"] == "member_limit" and invalid["reject"] == "invalid_contract"
    with ZipFile(file) as z, pytest.raises(ValueError):
        member(z, z.getinfo("../untrusted"))


def test_idea_no_active_xml(tmp_path):
    path = tmp_path / "demo.xlsx"
    with ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", "<!DOCTYPE x><x/>")
    with pytest.raises(ValueError, match="XML"):
        list(idea(path))


def test_split_purges_structural_overlap():
    def row(f, version, near):
        return dict(family=f, version=version, category="contract", payload={"service": f},
                    near=near, exact=f+version)
    rows = [row("adyen.com", "1", "a"), row("b", "1", "a"), row("b", "2", "b"),
            row("b", "3", "c"), row("x", "1", "c")]
    partitions(rows)
    assert [x["partition"] for x in rows] == [
        "reserved_family", "quarantine_overlap", "development", "reserved_version", "quarantine_overlap"]
    assert not any(leakage(rows).values())
    rows[1]["partition"] = "development"
    assert leakage(rows)["near"] == 1


def test_draft_specific_integer(tmp_path):
    path = tmp_path / "number.zip"
    with ZipFile(path, "w") as z:
        z.writestr("repo/validation/tests/type.json", json.dumps({"tests": [
            {"schema": {"type": "integer"}, "compatibility": draft,
             "tests": [{"data": 1.0, "valid": expected}]} for draft, expected in [("<=4", False), ("6", True)]]}))
    assert [replay(derive(dict(r, id="sample", partition="development"))) for r in schema(path)] == [422, 200]


def test_pipeline_integrity(tmp_path, monkeypatch):
    from app.evaluation.development import pipeline
    from app.evaluation.development.sources import FILES
    for filename in FILES.values():
        (tmp_path / filename).write_text("fixture")
    fault = dict(fault_type="timeout", severity="soft", trigger=dict(on_tool="search", on_nth_call=1), payload={})
    row = dict(domain="retrieval", toolset_id="retrieval_v1", split="train", task_id="one", difficulty="easy",
               tool_schemas=[{"name": "search", "properties": {}}], fault_plan=[fault])
    path = tmp_path / FILES["tools"]
    path.write_text("\n".join(json.dumps(x) for x in [row, row, dict(row, difficulty="hard")]))
    before = pipeline.hashes(tmp_path)
    monkeypatch.setattr(pipeline, "ADAPTERS", {"tools": tools})
    out = tmp_path / "private"
    stats = pipeline.build(tmp_path, out, batch=1)
    assert pipeline.hashes(tmp_path) == before
    assert stats["records"]["tools"]["projection_duplicates"] == 1
    assert stats["records"]["tools"]["raw_duplicates"] == 1
    assert stats["records"]["tools"]["near_additional"] == 1
    assert stats["verified_recoveries"] == 0 and stats["synthetic_replays"]["timeout"] == 2
    assert all(not json.loads(l)["trusted"] for l in (out / "nodes.jsonl").read_text().splitlines())
    with pytest.raises(FileExistsError):
        pipeline.build(tmp_path, out)
