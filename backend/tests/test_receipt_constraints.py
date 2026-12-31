"""Evidence must survive import, validation and business confirmation."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.broker.contracts import Contract
from app.registry.importers import schema


def outcome(shape, value, *, definitions=None, rule=None, status=200):
    projected = schema({"type": "object", "required": ["receipt"], "properties": {"receipt": shape}})
    contract = Contract({"responses": {"2XX": {"application/json": projected}}}, definitions or {})
    reply = SimpleNamespace(body={"receipt": value}, status_code=status, is_success=True)
    with patch.object(contract, "rule", return_value=rule):
        return contract.outcome(reply)


@pytest.mark.parametrize("fmt,good,bad", [
    ("date", "2024-02-29", "2026-02-30"),
    ("date-time", "2026-03-01T12:34:56Z", "2026-02-30T12:34:56Z"),
    ("time", "01:30:00+02:00", "25:61:00Z"),
    ("uuid", "12345678-1234-1234-1234-123456789abc", "invalid"),
    ("int32", 2**31-1, 2**31),
    ("int64", -(2**63), -(2**63)-1),
])
def test_supported_formats(fmt, good, bad):
    shape = {"type": "string" if isinstance(good, str) else "integer", "format": fmt}
    assert outcome(shape, good) == "verified"
    assert outcome(shape, bad) == "response_schema_mismatch"


@pytest.mark.parametrize("pattern,good,bad", [
    ("^[A-Z]+$", "PASS", "123"),
    ("^[a-z0-9_]{2,5}$", "x_3", "abcdef"),
    ("^[0-9]{3}$", "123", "123\n"),
])
def test_bounded_pattern(pattern, good, bad):
    shape = {"type": "string", "pattern": pattern}
    assert outcome(shape, good) == "verified"
    assert outcome(shape, bad) == "response_schema_mismatch"


@pytest.mark.parametrize("shape", [
    {"type": "string", "pattern": "^(a+)+$"},
    {"type": "string", "pattern": "["},
    {"type": "string", "format": "opaque-receipt"},
    {"type": "string", "const": "a"},
    {"not": {"$ref": "#/components/schemas/Missing"}},
    {"oneOf": [{"type": "string"}, {"unsupported": True}]},
    {"anyOf": [{"type": "string"}, {"pattern": ".*"}]},
    {"allOf": [{"type": "string"}, {"not": {"pattern": ".*"}}]},
    {"$ref": "#/components/schemas/Receipt", "maxLength": 1},
])
def test_unknown_evidence_never_confirms_even_with_success_rule(shape):
    rule = SimpleNamespace(matches=lambda body, failure=False: not failure)
    assert outcome(shape, "a", rule=rule, definitions={"Receipt": {"type": "string"}}) == "unconfirmed"
    assert outcome(shape, "a", status=202) == "pending"


def test_nested_receipt_and_references():
    shape = {"type": "array", "items": {"$ref": "#/components/schemas/Receipt"}}
    definitions = {"Receipt": schema({"type": "string", "format": "date"})}
    assert outcome(shape, ["2024-02-29"], definitions=definitions) == "verified"
    assert outcome(shape, ["2024-02-29", "2024-02-30"], definitions=definitions) == "response_schema_mismatch"
    assert outcome(shape, [], definitions=definitions) == "unconfirmed"


def test_legacy_unsupported_and_weak_evidence():
    assert schema({"pattern": "^(private|literal)$"}) == {"unsupported": True}
    for spec in ({"unsupported": True}, {}, True, {"type": "string", "nullable": True}):
        shape = {"required": ["receipt"], "properties": {"receipt": spec}}
        c = Contract({"responses": {"200": {"application/json": shape}}})
        for value in ("", None):
            reply = SimpleNamespace(body={"saved": True, "receipt": value}, status_code=200, is_success=True)
            assert c.outcome(reply) != "verified"
