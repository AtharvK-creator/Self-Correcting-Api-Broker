"""No dataset paths. All inputs in this module are disposable in-memory examples."""
from hashlib import sha256
import json

import pytest

from app.evaluation.finalprep.adapters import ARMS, Pins, prepare, verify_completion
from app.evaluation.finalprep.charts import TITLES, intervals


def catalog():
    return {"dry": {"openapi":"3.0.3", "info":{"version":"1", "title":"Dry run"},
                    "paths":{"/draft":{"put":{"responses":{"200":{"description":"OK"}}}}}}}


def command():
    return {"schema_version":"scap.command.v1","split":"holdout","contract":"dry","id":"private-111",
            "original_request":{"method":"PUT","path":"/draft","headers":{},"body":{"count":"2"},"query":{}}}


def setup_plan(*rows, docs=None, blocked=frozenset(), wrong_digest=False):
    content = b"\n".join(r if isinstance(r, bytes) else json.dumps(r).encode() for r in rows)
    bank = json.dumps(docs or catalog()).encode()
    fmt = rows[0]["schema_version"] if isinstance(rows[0],dict) else "scap.command.v1"
    pins = Pins(fmt,len(rows),sha256(content).hexdigest(),sha256(bank).hexdigest())
    return prepare(content+b" " if wrong_digest else content,bank,pins,excluded=blocked)


def test_private_scenario_projection_and_isolation():
    case = dict(schema_version="scap.scenario.v1",split="holdout",source="private-source",
                id="private-111",contract="dry",method="PUT",path="/draft",body={"count":"2"},
                first={"status":422},category="type",expected="recovered",second={"status":201},
                corrected={"count":2})
    plan = setup_plan(case)
    jobs = list(plan.jobs())
    assert [job[1] for job in jobs] == list(ARMS)
    assert plan.identifiers == ("private-111",)
    assert not any(key in json.dumps(jobs) for key in ("private", "corrected", "422", "201", "recovered"))
    jobs[0][3]["body"]["count"] = "changed"
    assert jobs[1][3] == next(plan.jobs())[3]
    with pytest.raises(ValueError):
        setup_plan(dict(case,review=True))


def test_preflight_rejects_integrity_errors():
    row = command()
    plan = setup_plan(row)
    digest = sha256(plan.public[0]).hexdigest()
    with pytest.raises(ValueError):
        setup_plan(row,blocked=frozenset({digest}))
    with pytest.raises(ValueError):
        setup_plan(row,wrong_digest=True)
    with pytest.raises(ValueError):
        setup_plan(row,dict(row,id="different"))
    with pytest.raises(ValueError):
        setup_plan(row,row)
    with pytest.raises(ValueError):
        setup_plan(json.dumps(row).replace('{"schema_version"', '{"id":"extra","schema_version"').encode())
    with pytest.raises(ValueError):
        setup_plan(row,b"x"*65537)


@pytest.mark.parametrize("patch", [
    {"split":"development"}, {"expected":"recovered"}, {"contract":"absent"},
    {"original_request":dict(command()["original_request"],headers={"Authorization":"sensitive"})},
    {"original_request":dict(command()["original_request"],body={"hidden":{"allowed_corrections":[]}})},
    {"original_request":dict(command()["original_request"],path="/other")},
    {"original_request":dict(command()["original_request"],path="//example.invalid")},
])
def test_command_rejections(patch):
    with pytest.raises(ValueError):
        setup_plan(dict(command(),**patch))


def test_catalog_rejects_external_and_private():
    for patch in ({"$ref":"https://remote.invalid"}, {"x-expected-action":"repair"},
                  {"example":{"result":"private"}}):
        docs = catalog()
        docs["dry"]["paths"]["/draft"]["put"].update(patch)
        with pytest.raises(ValueError):
            setup_plan(command(),docs=docs)


def test_paired_completion():
    second = command()
    second["id"] = "different"
    second["original_request"]["body"]["count"] = "3"
    plan = setup_plan(command(),second)
    traces = [dict(index=i, arm=a, fixture=str(i), calls=[wire], invocations=0, mock=m)
              for i,a,_,wire,m in plan.jobs()]
    assert traces[6]["arm"]=="B1"
    assert verify_completion(plan,reversed(traces))==12
    for patch in ({"fixture":"1"},{"arm":"B5"},{"invocations":1},{"mock":True},
                  {"calls":traces[6]["calls"]},{"calls":traces[0]["calls"]*3}):
        with pytest.raises(ValueError):
            verify_completion(plan,[dict(traces[0],**patch),*traces[1:]])
    with pytest.raises(ValueError):
        verify_completion(plan,traces[:-1])


def test_unavailable_precision_and_mismatched_denominator():
    metrics = {a:{k:dict(k=0,n=1) for k in TITLES} for a in ARMS}
    metrics["B1"]["precision"]["n"] = 0
    assert intervals(metrics)["precision"][1] is None
    metrics["B2"]["repair"]["n"] = 2
    with pytest.raises(ValueError):
        intervals(metrics)
