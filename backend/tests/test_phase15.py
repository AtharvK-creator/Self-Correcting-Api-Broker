from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.broker.contracts import Contract
from app.broker.resilience import retry_after
from app.config import VerificationRule
from app.evaluation.scenarios import CATEGORIES, ingest
from tests_integration.resilience_cases import cases


def test_ingestion():
    original = list(cases())
    assert len(original) == 160 and all(sum(c.category == group for c in original) == 16 for group in CATEGORIES)
    assert list(ingest(c.model_dump_json() for c in original)) == original
    row = original[0].model_dump()
    with pytest.raises(ValueError, match="Duplicate"):
        list(ingest([row, row]))
    with pytest.raises(ValueError, match="limit"):
        list(ingest([row, row], limit=1))
    for invalid in (dict(row, path="//external"), dict(row, schema_version="unknown"), dict(row, second=None),
                    dict(row, headers={"Authorization": "secret"}), dict(row, first={"status": 700}), "bad json"):
        with pytest.raises(ValueError, match="Invalid scenario"):
            list(ingest([invalid]))


@pytest.mark.parametrize("raw,expected", [("30", 30), (None, 0), ("-1", 0), ("???", 0),
    ("Fri, 01 Jan 2027 00:00:03 GMT", 3), ("Fri, 01 Jan 2021 00:00:00 GMT", 0)])
def test_retry_after(raw, expected):
    assert retry_after(raw, datetime(2027, 1, 1, tzinfo=timezone.utc)) == expected


@pytest.mark.parametrize("path", ["https://other.invalid/job", "//other/{correlation_id}", "/../{correlation_id}",
                                  "/jobs/constant", "/jobs/{correlation_id}?key=x"])
def test_status_path(path):
    with pytest.raises(ValidationError):
        VerificationRule(success={"saved": True}, status_path=path)


@pytest.mark.parametrize("body,expected", [
    ({}, "unconfirmed"), ({"saved": 1}, "unconfirmed"), ({"saved": True}, "verified"),
    ({"saved": True, "processed": False}, "business_failure"),
    ({"success": True, "transaction_status": "cancelled"}, "business_failure"),
    ({"state": "queued"}, "pending"), ("OK", "unconfirmed")])
def test_no_schema(body, expected):
    reply = SimpleNamespace(status_code=200, is_success=True, body=body)
    assert Contract().outcome(reply) == expected
