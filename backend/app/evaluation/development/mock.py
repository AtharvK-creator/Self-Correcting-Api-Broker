"""Closed, in-process mock. No live URLs, arbitrary operations or memory writers."""
from app.evaluation.scenarios import ingest
from .sources import kind

SAMPLES = {"null": None, "integer": 1, "number": 1.5, "object": {}, "array": [],
           "string": "sample", "boolean": False}


def derive(row):
    if row["partition"] != "development":
        return None
    p = row["payload"]
    if row["category"] == "schema" and p["primitive"] and not p["resources"]:
        path = "/local/type"
        value = SAMPLES[p["instance_type"]]
        if p["instance_type"] == "integer" and p["float_literal"]:
            value = float(value)
        body = {"type": p["primitive"], "value": value,
                "strict_integer": p["compatibility"] in {"<=4", "=4", "=3", "<=3", "3,<=4"}}
        status = 200 if p["valid"] else 422
        category = "schema"
    elif row["category"] == "failure" and len(p["faults"]) == 1 and p["faults"][0]["call"] == 1:
        label = p["faults"][0]["kind"]
        if label not in ("timeout", "rate_limit", "authz"):
            return None
        # Controlled mappings, not observed HTTP results.
        category, status = {"timeout": ("transport", "timeout"), "rate_limit": ("rate", 429),
                            "authz": ("access", 403)}[label]
        path, body = "/local/fault", {"fault": label}
    else:
        return None
    return dict(schema_version="scap.scenario.v1", id="derived-" + row["id"], source="phase16a-derived",
                split="development", category=category, contract="mock-v1", method="POST", path=path,
                body=body, first={"status": status}, expected="success" if status == 200 else "failure")


def replay(record):
    """Validate the v1 wire envelope and simulate exactly one dispatch, independently of expected status."""
    row, = ingest([record])
    if (row.split != "development" or row.source != "phase16a-derived" or row.contract != "mock-v1"
            or row.second or row.method != "POST" or row.query or row.review):
        raise ValueError("Not a development mock")
    if row.path == "/local/type" and set(row.body) == {"value", "type", "strict_integer"} and row.body["type"] in SAMPLES:
        actual, desired = kind(row.body["value"]), row.body["type"]
        if row.body["strict_integer"] and type(row.body["value"]) is float:
            actual = "number"
        status = 200 if actual == desired or (desired == "number" and actual == "integer") else 422
    elif row.path == "/local/fault" and set(row.body) == {"fault"}:
        status = {"timeout": "timeout", "authz": 403, "rate_limit": 429}.get(row.body["fault"])
    else:
        raise ValueError("No mock route")
    if status is None or row.first.status != status or row.expected != ("success" if status == 200 else "failure"):
        raise ValueError("Mock result mismatch")
    return status
