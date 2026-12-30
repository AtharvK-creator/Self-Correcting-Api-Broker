"""Independent inventory fixture. The oracle never reads the broker's candidate scores."""
import json
import uuid

from app.broker.upstream import UpstreamExecutionError
from app.config import get_settings
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import client, scopes
from tests_integration.test_phase13 import install, response, transport


def inventory_spec():
    item = {"type": "object", "required": ["units", "bin"], "additionalProperties": False,
            "properties": {"units": {"type": "integer", "minimum": -20, "maximum": 250},
                           "bin": {"type": "integer", "enum": [0, 1, 2]},
                           "memo": {"type": "string"}}}
    operation = {"responses": {"200": {"description": "Updated", "content": {"application/json": {
        "schema": {"type": "object", "required": ["stock"], "properties": {"stock": {"type": "integer"}}}}}}}}
    write = dict(operation, requestBody={"required": True, "content": {"application/json": {"schema": item}}})
    return json.dumps({"openapi": "3.1.0", "info": {"title": "Warehouse", "version": "2"},
                       "servers": [{"url": "https://warehouse.example.org"}],
                       "paths": {"/stock": {"put": write, "post": write, "get": operation}}})


# Input, initial failure, independently labeled outcome and expected wire body.
ROWS = [
    ("zero", "PUT", "0", 1, "type", "recovered", (0, 1)),
    ("decrement", "PUT", "-7", 2, "invalid", "recovered", (-7, 2)),
    ("batch", "PUT", "250", "0", "type", "recovered", (250, 0)),
    ("enum", "PUT", 10, "2", "type", "recovered", (10, 2)),
    ("out_of_range", "PUT", "251", 1, "type", "recovery_failed", None),
    ("bad_enum", "PUT", "7", "3", "type", "recovery_failed", None),
    ("leading_zero", "PUT", "07", 1, "type", "recovery_failed", None),
    ("decimal", "PUT", "2.4", 1, "type", "recovery_failed", None),
    ("boolean", "PUT", True, 1, "type", "recovery_failed", None),
    ("unsafe_write", "POST", "9", 1, "type", "recovery_failed", None),
    ("late_ack", "PUT", "2", 1, "type", "accepted", (2, 1)),
    ("bad_response", "PUT", "3", 1, "type", "recovery_failed", (3, 1)),
    ("read_timeout", "GET", None, None, "timeout", "recovered", ()),
    ("permanent_timeout", "GET", None, None, "timeout", "recovery_failed", ()),
    ("ambiguous_write", "POST", 7, 1, "timeout", "recovery_failed", None),
]


async def test_inventory(client, sessions, scopes, monkeypatch):
    await install(client, sessions, scopes[0], integer_policy=True)
    monkeypatch.setattr(get_settings(), "llm_enabled", False)
    result = await client.post("integrations/import/openapi", files={"file": ("store.json", inventory_spec())})
    assert result.status_code == 200, result.text
    api = result.json()["apis"][0]["api_id"]
    verified = []
    dispatches = 0

    for name, method, units, bin_id, failure, expected, second in ROWS:
        body = None if method == "GET" else {"units": units, "bin": bin_id, "memo": "009"}
        calls = []

        async def upstream(**kw):
            calls.append(kw)
            assert kw["url"] == "https://warehouse.example.org/stock" and kw["method"] == method
            assert kw["headers"] == calls[0]["headers"] and kw["query_params"] == {"zone": "east"}
            if len(calls) == 1:
                assert kw["body"] == body
                if failure == "timeout":
                    raise UpstreamExecutionError("timed out")
                return response(kw, 422, {"error": failure + " error"})
            if name == "permanent_timeout":
                raise UpstreamExecutionError("timed out")
            if name == "late_ack":
                return response(kw, 202, {"stock": 2})
            if name == "bad_response":
                return response(kw, 200, {"stock": "unknown"})
            return response(kw, 200, {"stock": 25})

        transport(monkeypatch, upstream)
        payload = dict(api_id=api, method=method, endpoint_path="/stock", body=body,
                       query_params={"zone": "east"}, headers={"X-Trace": uuid.uuid4().hex})
        r = await client.post("broker/execute", json=payload)
        assert r.status_code == 200 and r.json()["status"] == expected, (name, r.text)
        assert len(calls) == 1 + int(second is not None), name
        dispatches += len(calls)
        if second:
            actual = calls[-1]["body"]
            assert actual == {"units": second[0], "bin": second[1], "memo": "009"}
            assert type(actual["units"]) is type(actual["bin"]) is int
        elif second == ():
            assert calls[0] == calls[1]
        if expected == "recovered":
            verified.append(name)
    assert len(verified) == 5 and dispatches == 23
    print("MATRIX14", len(ROWS), "scenarios", dispatches, "dispatches", verified)
