"""Proposed SCAB contract regression cases. Place under backend/tests/."""
from types import SimpleNamespace
from unittest.mock import patch

from app.broker.contracts import Contract
from app.registry.importers import schema


def receipt_outcome(receipt_spec, value, status=200):
    projected = schema({
        "type": "object",
        "required": ["receipt"],
        "properties": {"receipt": receipt_spec},
        "additionalProperties": False,
    })
    contract = Contract(
        snapshot={"responses": {str(status): {"application/json": projected}}},
        version="00000000-0000-0000-0000-000000000001",
    )
    response = SimpleNamespace(status_code=status, is_success=True, body={"receipt": value})
    with patch.object(contract, "rule", return_value=None):
        return contract.outcome(response)


def test_invalid_calendar_date_cannot_confirm_success():
    result = receipt_outcome({"type": "string", "format": "date"}, "2026-02-30")
    assert result != "verified", result


def test_unchecked_pattern_cannot_confirm_success():
    result = receipt_outcome({"type": "string", "pattern": "^[A-Z]+$"}, "123")
    assert result != "verified", result


def test_enforced_length_is_a_negative_control():
    result = receipt_outcome({"type": "string", "minLength": 5}, "123")
    assert result == "response_schema_mismatch", result


def test_accepted_is_pending():
    assert receipt_outcome({"type": "integer"}, 14, 202) == "pending"


def test_valid_simple_receipt_still_supported():
    result = receipt_outcome({"type": "integer", "minimum": 1}, 14)
    assert result == "verified", result
