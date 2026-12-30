"""Conversion must be lossless, schema-directed and independent of provider values."""
import pytest

from app.broker.contracts import Contract, ExecutionData
from app.recovery.safety.validator import replay_safe


def integer_contract(**extra):
    props = {"quantity": {"type": "integer", **extra}, "note": {"type": "string"}}
    return Contract({"request": {"properties": props, "required": ["quantity"]}}, version="v1")


@pytest.mark.parametrize("value", ["0", "-1", "73", "-9007199254740991", "9007199254740991"])
def test_lossless_integer(value):
    contract = integer_contract()
    original = ExecutionData({"X": "ok"}, {"quantity": "42"}, {"quantity": value, "note": "05"})
    changes = contract.integer_edits(original)
    assert changes == [{"location": "body", "field": "quantity"}]
    assert contract.allows("normalize_field_type", changes, original)
    fixed = original.changed("normalize_field_type", changes)
    assert fixed.body == {"quantity": int(value), "note": "05"}
    assert original.body["quantity"] == value and fixed.query_params == {"quantity": "42"}
    assert not contract.integer_edits(fixed)


@pytest.mark.parametrize("value", ["", " 5", "5 ", "+1", "0001", "-0", "2.0", "1e3", "0xA", "1_000",
                                   "NaN", "Infinity", "１", "9007199254740992", "9"*100, None, False, 2.5, {}])
def test_ambiguous_numeric_values(value):
    contract = integer_contract()
    wire = ExecutionData({}, {}, {"quantity": value})
    assert not contract.integer_edits(wire)
    assert not contract.allows("normalize_field_type", [{"location": "body", "field": "quantity"}], wire)


def test_constraints_and_unsupported_changes():
    wire = ExecutionData({}, {}, {"quantity": "2147483648"})
    for contract in [Contract(), integer_contract(format="int32"), integer_contract(maximum=100),
                     integer_contract(minimum=9999999999), integer_contract(enum_hashes=[])]:
        assert not contract.integer_edits(wire)
    contract = integer_contract()
    for edit in ({"location": "body", "field": "quantity", "value": 4},
                 {"location": "query", "field": "quantity"}):
        assert not contract.allows("normalize_field_type", [edit], wire)
    contract.ambiguous = True
    assert not contract.integer_edits(wire)
    contract.ambiguous = False
    assert not contract.integer_edits(ExecutionData({}, {}, {"quantity": "1", "note": False}))
    contract.snapshot["request"]["properties"]["token"] = {"type": "integer"}
    assert not contract.integer_edits(ExecutionData({}, {}, {"quantity": 1, "token": "5"}))
    with pytest.raises(ValueError):
        wire.changed("unknown", [{"field": "quantity"}])


def test_replay_requires_idempotence():
    for method in ("GET", "HEAD", "OPTIONS", "PUT", "DELETE"):
        assert replay_safe(method)
    for method in ("POST", "PATCH"):
        assert not replay_safe(method)
        assert replay_safe(method, True)
