"""Synthetic development contracts. No calls or labels from independent evaluation sets."""
from app.evaluation.development.sources import encode, key


def spec(field):
    props = {field: {"type": "integer", "minimum": 1, "maximum": 10000},
             "enabled": {"type": "boolean"}, "note": {"type": "string"},
             "profile": {"type": "object", "required": ["count"], "additionalProperties": False,
                         "properties": {"count": {"type": "integer", "minimum": 1}}},
             "when": {"type": "string", "format": "date-time"}}
    request = {"type": "object", "required": [field], "additionalProperties": False, "properties": props}
    reply = {"type": "object", "required": ["saved"], "properties": {"saved": {"type": "boolean"}}}
    put = {"requestBody": {"required": True, "content": {"application/json": {"schema": request}}},
           "responses": {"200": {"description": "Saved", "content": {"application/json": {"schema": reply}}}}}
    return {"openapi": "3.0.1", "info": {"title": "Offline records", "version": "1"},
            "servers": [{"url": "https://mock.invalid"}], "paths": {"/record": {"put": put}}}


def cases(anchor, probe):
    """Freeze the fault and oracle before seeing a candidate. Alternate request shapes per split."""
    f = anchor["field"]
    left, right = f.split("_")
    camel = left + right.capitalize()
    n = 7231 if probe else 51
    base = {f: n}
    context = {"note": "new"} if probe else {}
    result = []

    def add(category, original, code, message, expected=None, target=None, fault=None):
        rid = key([anchor["operation"], original, code, message, fault])
        result.append(dict(id=rid, anchor=anchor, category=category, request=original,
                           status=code, error=message, expected=expected, target=target,
                           fault=fault, split="probe" if probe else "discovery"))

    for alias, extra in [(camel, {}), (f.upper(), context), (f.replace("_", "-"), {"enabled": probe})]:
        add("parameter", {alias: n, **extra}, 400, "unknown field", "parameter_rename", {**base, **extra})
    add("type", {f: str(n)}, 422, "type error", "normalize_field_type", base)
    add("type", {f: str(n+1), "enabled": True, **context}, 400, "invalid input",
        "normalize_field_type", {f: n+1, "enabled": True, **context})
    add("nested", {**base, "profile": {"count": str(n)}}, 422, "type error",
        "nested_integer", {**base, "profile": {"count": n}})
    add("boolean", {**base, "enabled": "false" if probe else "true"}, 422, "type error",
        "strict_boolean", {**base, "enabled": not probe})
    date = "2026-06-01" if probe else "2026-04-28"
    add("datetime", {**base, "when": date+" 03:10:00 UTC"}, 422, "format error",
        "utc_format", {**base, "when": date+"T03:10:00Z"})
    # The server contradicts the contract. Never guess the missing optional note.
    add("missing_optional", base, 422, "missing optional note")
    add("schema", {f: "-7" if probe else "0"}, 422, "schema mismatch")
    add("schema", {"note": date}, 422, "missing required field")
    add("rate", {**base, **context}, 429, "limited", "retry_after", {**base, **context})
    add("timeout", base, "timeout", "timed out", "retry_after", base)
    add("connection", {**base, **context}, "connection", "connection lost", "retry_after", {**base, **context})
    add("business", base, 200, "declined")
    add("unrecoverable", base, 403 if probe else 401, "denied")
    add("ambiguous", {f: "001" if probe else "+12"}, 422, "type error")
    add("ambiguous", {**base, camel: n+1}, 400, "unknown field")
    # Independently controlled negative second responses. No successful side effect.
    add("unsuccessful", {camel: n, "note": date}, 400, "unknown field", fault="false_ack")
    add("unsuccessful", {f: str(n), "note": date}, 422, "type error", fault="pending")
    return result


def verified(case, calls, result, receipts):
    return bool(case["expected"] and len(calls) == 2 and result == "recovered"
                and encode(calls[1]) == encode(case["target"]) and receipts == [key(case["target"])])
