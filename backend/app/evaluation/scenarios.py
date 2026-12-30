"""Versioned, transport-independent local scenarios. Parsing has no execution or database side effects."""
from collections.abc import Iterable
import json
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

Category = Literal["parameter", "type", "schema", "rate", "transport", "access",
                   "business", "graph", "unrecoverable", "unsafe"]
CATEGORIES = get_args(Category)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Reply(Record):
    status: int | Literal["timeout", "connection"]
    body: dict[str, JsonValue] = Field(default_factory=dict)
    retry_after: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def valid_status(self):
        if isinstance(self.status, int) and not 100 <= self.status <= 599:
            raise ValueError("Invalid HTTP status")
        return self


class Scenario(Record):
    schema_version: Literal["scap.scenario.v1"]
    id: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")
    source: str = Field(min_length=1, max_length=100)
    split: Literal["development", "holdout", "regression"]
    category: Category
    contract: str = Field(min_length=1, max_length=100)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    path: str = Field(pattern=r"^/[a-zA-Z0-9/_-]*$", max_length=512)
    body: dict[str, JsonValue]
    query: dict[str, JsonValue] = Field(default_factory=dict)
    first: Reply
    corrected: dict[str, JsonValue] | None = None
    second: Reply | None = None
    expected: Literal["success", "failure", "recovered", "recovery_failed", "accepted", "approval_required"]
    review: bool = False

    @model_validator(mode="after")
    def consistent(self):
        if (self.corrected is None) != (self.second is None):
            raise ValueError("Specify both corrected payload and second response")
        if (self.review or self.expected == "recovered") and not self.second:
            raise ValueError("Missing correction")
        if "//" in self.path:
            raise ValueError("Only local relative paths are supported")
        return self


def ingest(records: Iterable[dict | str], *, limit=500):
    """Stream mappings or JSONL lines from a caller-provided iterable. Reject duplicate IDs."""
    seen = set()
    for index, raw in enumerate(records, 1):
        if index > limit:
            raise ValueError("Scenario limit exceeded")
        try:
            if isinstance(raw, str):
                if len(raw) > 65536:
                    raise ValueError
                raw = json.loads(raw)
            if len(json.dumps(raw, allow_nan=False)) > 65536:
                raise ValueError
            item = Scenario.model_validate(raw)
        except (ValueError, TypeError, RecursionError):
            raise ValueError(f"Invalid scenario at row {index}") from None
        if item.id in seen:
            raise ValueError(f"Duplicate scenario at row {index}")
        seen.add(item.id)
        yield item


def ingest_batches(records: Iterable[dict | str], *, size=250):
    """Apply v1 checks per bounded batch and keep IDs unique across the stream."""
    from itertools import islice
    if type(size) is not int or not 1 <= size <= 500:
        raise ValueError("Batch size must be between 1 and 500")
    seen = set()
    source = iter(records)
    while batch := list(islice(source, size)):
        parsed = list(ingest(batch))
        if any(row.id in seen for row in parsed):
            raise ValueError("Duplicate scenario across batches")
        seen.update(row.id for row in parsed)
        yield parsed
