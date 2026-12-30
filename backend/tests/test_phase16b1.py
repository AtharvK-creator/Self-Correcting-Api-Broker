"""Contract transformations, ranking independence and offline split boundaries."""
from types import SimpleNamespace as NS

import pytest

from app.broker.contracts import Contract, ExecutionData
from app.broker.transforms import proposal, supported
from app.evaluation.learning.comparison import retrieval
from app.evaluation.learning.expansion import examples, rerank, select
from app.registry.importers import schema
from app.recovery.safety.validator import SafetyValidator
from app.recovery.policy.engine import PolicyDecision


def fixture(props, body):
    shape = schema({"type": "object", "required": list(props), "properties": props})
    return Contract({"request": shape, "transform_projection": 1}, version="1"), ExecutionData({}, {}, body)


BOOL = {"type": "boolean"}
ARRAY = {"type": "array", "items": {"type": "integer"}, "x-scap-singleton": True}
DEFAULT = dict(BOOL, default=False, **{"x-scap-use-default": True})


@pytest.mark.parametrize("spec,raw,expected", [
    (BOOL, "false", False), (BOOL, "true", True), (ARRAY, 7, [7]),
    ({"type": "object", "properties": {"count": {"type": "integer"}}}, {"count": "7"}, {"count": 7}),
    ({"type": "string", "format": "date"}, "2024/02/29", "2024-02-29"),
    ({"type": "string", "format": "date-time"}, "2024-03-10 02:30:00 UTC", "2024-03-10T02:30:00Z"),
    ({"type": "string", "format": "time"}, "23:59:59 UTC", "23:59:59Z"),
])
def test_lossless(spec, raw, expected):
    contract, data = fixture({"field": spec}, {"field": raw})
    edits, fixed = proposal(contract, data)
    assert contract.allows("contract_transform", edits, data)
    assert fixed.body == {"field": expected} and data.body == {"field": raw}
    assert not proposal(contract, fixed)[0]
    assert not contract.allows("contract_transform", [dict(edits[0], value="untrusted")], data)
    contract.ambiguous = True
    assert not contract.allows("contract_transform", edits, data)


@pytest.mark.parametrize("spec,raw", [
    (BOOL, "0"), (BOOL, "TRUE"), (BOOL, " yes "), (BOOL, 1),
    (dict(BOOL, const=True), "false"), (dict(BOOL, enum=[True]), "false"),
    (ARRAY, "1,2"), (ARRAY, True), (dict(ARRAY, minItems=2), 3),
    ({"type": "array", "items": BOOL}, False),
    ({"type": "string", "format": "date"}, "03/04/2026"),
    ({"type": "string", "format": "date"}, "2025/02/29"),
    ({"type": "string", "format": "time"}, "25:00:00 UTC"),
    ({"type": "string", "format": "date-time"}, "2024-03-10 02:30:00"),
    ({"type": "object", "properties": {"count": {"type": "integer"}}}, {"count": "001"}),
    ({"type": "object", "properties": {"access_token": BOOL}}, {"access_token": "true"}),
])
def test_reject(spec, raw):
    assert proposal(*fixture({"field": spec}, {"field": raw})) == ([], None)


def test_defaults_and_bounds():
    c, d = fixture({"include_meta": DEFAULT}, {})
    edits, fixed = proposal(c, d)
    assert fixed.body == {"include_meta": False} and "value" not in edits[0]
    c.snapshot.pop("transform_projection")
    assert not proposal(c, d)[0]
    for key, spec in [("amount", DEFAULT), ("include_meta", BOOL), ("include_meta", dict(BOOL, default=False)),
                      ("include_meta", dict(DEFAULT, default=True))]:
        assert not proposal(*fixture({key: spec}, {}))[0]
    assert not proposal(*fixture({"a": BOOL, "b": BOOL}, {"a": "true", "b": "true"}))[0]
    assert not supported([dict(path=["role"], location="body", op="boolean")])


def test_replay_guards():
    v = SafetyValidator(registered_host="mock.invalid")
    for method, attempts in [("POST", 1), ("PUT", 2)]:
        assert not v.validate(candidate={"type": "contract_transform", "changes": []},
                              policy_decision=PolicyDecision(tier="AUTO_ELIGIBLE",
                                  action_type="contract_transform", reason="fixture"),
                              method=method, upstream_attempt_count=attempts).passed


def test_recall_independent_of_execution():
    anchor = dict(field="test_id", operation="one", fresh=True)
    discovery, probe = [examples(anchor, split) for split in (False, True)]
    assert not {r["id"] for r in probe} & {r["id"] for r in discovery}
    row = dict(probe[0], arm="B5", ranking=["a"], verified=False)
    memory = {"a": {"candidate": dict(action="contract_transform",
              changes=[dict(op="singleton", location="body", path=["codes"])])}}
    assert retrieval(row, memory) == 1
    assert retrieval(dict(row, verified=True, ranking=[]), memory) == 0


def test_fusion_support_and_fallback():
    def entry(action):
        return NS(rank_score=.4, candidate=NS(action_type=action, confidence=.9, changes=[],
                  safety_passed=True, provenance="DETERMINISTIC"))
    index = NS(records={"a": {"candidate": dict(action="supported", changes=[])}})
    row = dict(ranking=["a"], support={"a": .9})
    x, y = entry("other"), entry("supported")
    assert rerank(index, row, [x, y])[0] is y
    assert rerank(index, row, [x])[0] is x
    with pytest.raises(ValueError):
        select(index, row, dict(passed=False))
