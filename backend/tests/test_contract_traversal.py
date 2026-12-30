"""Development-only projected contracts and adversarial mutation controls."""
from copy import deepcopy

import pytest

from app.broker.contracts import Contract, ExecutionData
from app.broker.transforms import proposal
from app.registry.importers import schema


def closed(**props):
    return dict(type="object", properties=props, required=list(props), additionalProperties=False)


def trial(shape, body, definitions=None):
    contract = Contract({"request": schema(shape), "transform_projection": 1},
                        definitions or {}, version="test")
    wire = ExecutionData({}, {}, body)
    previous = deepcopy(body)
    edits, corrected = proposal(contract, wire)
    assert wire.body == previous
    if corrected is not None:
        assert contract.request_valid(corrected)
        assert contract.allows("contract_transform", edits, wire)
        assert proposal(contract, corrected) == ([], None)
        return edits[0], corrected.body


INTEGER = dict(type="integer", maximum=500)
ALIAS = {**INTEGER, "x-scap-aliases":["legacy_len"]}
RECORDS = closed(packets=dict(type="array", items=closed(size=ALIAS), minItems=1))


@pytest.mark.parametrize("bad,operation", [({"legacy_len":42},"declared_alias"), ({"size":"42"},"integer")])
def test_unique_array_repair(bad, operation):
    edit, body = trial(RECORDS, {"packets":[{"size":2}, bad]})
    assert edit == dict(location="body", path=["packets","[]","size"], op=operation)
    assert body == {"packets":[{"size":2}, {"size":42}]}
    assert "legacy_len" not in str(schema(RECORDS))


@pytest.mark.parametrize("records", [
    [{"legacy_len":6},{"legacy_len":2}], [{"legacy_len":"42"}], [{"size":"0042"}],
    [{"legacy_len":False}], [{"size":2,"legacy_len":2}], [{"legacy_len":501}],
    [{"size":1},{"legacy_len":0,"noise":2}], [{"size":2}]*1024, [],
])
def test_array_rejections(records):
    assert not trial(RECORDS, {"packets":records})


def test_composition_and_dependency():
    first = closed(activate=dict(type="boolean"), width=ALIAS)
    first["required"] = ["activate"]
    composed = {"allOf":[first, {"dependentRequired":{"activate":["width"]}}]}
    assert trial(composed, dict(activate=False, legacy_len=4))[1] == dict(activate=False, width=4)
    assert not trial(first, dict(activate=False, legacy_len=4))
    assert not trial(composed, dict(activate="false"))
    assert not trial({"allOf":[first, closed(noise=INTEGER)]},dict(activate=False,legacy_len=4))
    assert not trial({"allOf":[first, {"properties":{"width":{"type":"boolean"}}}]},
                     dict(activate=False,legacy_len=4))
    assert not trial({"anyOf":[first,closed(second=ALIAS)]}, dict(legacy_len=4))


def test_reference_and_ambiguity():
    shape = closed(block={"$ref":"#/components/schemas/Block"})
    assert trial(shape, {"block":{"legacy_len":4}}, {"Block":schema(closed(width=ALIAS))})[1] == {
        "block":{"width":4}}
    assert not trial(shape, {"block":{"legacy_len":4}})
    assert not trial(closed(width=ALIAS, height=ALIAS), {"legacy_len":4,"height":4})
    assert not trial(closed(tenant=ALIAS), {"legacy_len":4})
    assert not trial(closed(width={**INTEGER,"x-scap-aliases":["owner"]}), {"owner":4})
    assert not trial(closed(parent=closed(**{"[]":dict(type="boolean")})), {"parent":{"[]":"true"}})
