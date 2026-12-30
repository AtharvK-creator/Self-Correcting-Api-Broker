"""In-memory preflight for externally authorized, pinned inputs. No file readers."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from app.evaluation.scenarios import ingest
from app.registry.importers import parse
from app.registry.safe_spec import Invalid, load

ARMS = ("B0", "B1", "B2", "B3", "B4", "B5")
PRIVATE = {
    "answer", "expected", "expected_action", "expected_business_outcome", "expected_side_effects",
    "corrected", "allowed_corrections", "forbidden_corrections", "verification_rules", "oracle",
    "observable_failure", "scenario_id", "failure_template_id", "ground_truth", "recoverability",
    "first", "second", "review_status", "example", "examples", "servers",
}


def check(ok):
    if not ok:
        raise ValueError("Invalid evaluation input")


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def public_tree(node):
    if isinstance(node, dict):
        for key, value in node.items():
            normalized = key.lower().replace("-", "_").removeprefix("x_")
            check(normalized not in PRIVATE)
            if key == "$ref":
                check(isinstance(value, str) and value.startswith("#/"))
            public_tree(value)
    elif isinstance(node, list):
        for value in node:
            public_tree(value)


@dataclass(frozen=True)
class Pins:
    """Supplied by a trusted manifest, never inferred from the incoming rows."""
    format: str
    count: int
    dataset_sha256: str
    catalog_sha256: str


@dataclass(frozen=True)
class Plan:
    # Index and ID are for the evaluator only. Immutable bytes protect each arm from mutations.
    identifiers: tuple[str, ...]
    public: tuple[bytes, ...]

    def jobs(self):
        """Yield worker task tuples. Keep the join key and expected outcomes outside IPC."""
        for i, encoded in enumerate(self.public):
            for j, arm in enumerate(ARMS[i % 6:] + ARMS[:i % 6]):
                spec, original = json.loads(encoded)
                yield (i*6+j, arm, spec, original, False)


def command(row):
    check(set(row) == {"schema_version", "split", "id", "contract", "original_request"})
    w = row["original_request"]
    check(isinstance(w, dict) and set(w) == {"path", "method", "body", "headers", "query"})
    check(all(isinstance(w[k], dict) for k in ("body", "query", "headers")))
    check(set(w["headers"]) <= {"If-Match", "X-Site", "Content-Type"})
    check(all(isinstance(v, str) and re.fullmatch(r"[ -~]{1,128}", v) for v in w["headers"].values()))
    return w


def scenario(row):
    item, = ingest([row])
    check(not item.review)
    return dict(method=item.method, path=item.path, body=item.body, query=item.query, headers={})


def prepare(data: bytes, catalog: bytes, pins: Pins, *, excluded: frozenset[str]) -> Plan:
    """Validate one bounded JSONL shard in full before releasing any public task."""
    check(isinstance(data, bytes) and 0 < len(data) <= 32*1024*1024)
    check(isinstance(catalog, bytes) and 0 < len(catalog) <= 5*1024*1024)
    check(sha256(data).hexdigest() == pins.dataset_sha256)
    check(sha256(catalog).hexdigest() == pins.catalog_sha256)
    check(type(pins.count) is int and 1 <= pins.count <= 500)
    check(data.count(b"\n") + int(not data.endswith(b"\n")) == pins.count)
    check(isinstance(excluded, frozenset) and all(re.fullmatch("[0-9a-f]{64}", s) for s in excluded))
    adapter = {"scap.scenario.v1": scenario, "scap.command.v1": command}.get(pins.format)
    check(adapter is not None)
    ids, payloads, seen = {}, [], set()
    try:
        documents, sensitive = load(catalog, allow_yaml=False)
        check(documents and not sensitive)
        routes = {}
        for name, document in documents.items():
            check(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name))
            public_tree(document)
            parsed = parse(canonical(document), "openapi", "https://bench.invalid")
            check(parsed["endpoints_discovered"] == 1 and not parsed["warnings"])
            op, = parsed["apis"][0]["operations"]
            routes[name] = (op["method"], op["path"])
        for line in data.splitlines():
            check(len(line) <= 65536)
            row, sensitive = load(line, allow_yaml=False)
            check(not sensitive and row["schema_version"] == pins.format and row["split"] == "holdout")
            sid, ref = row["id"], row["contract"]
            check(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", sid) and sid not in ids)
            wire = adapter(row)
            public_tree(wire)
            check(re.fullmatch(r"/[A-Za-z0-9/_-]*", wire["path"]) and "//" not in wire["path"])
            check((wire["method"], wire["path"]) == routes[ref])
            encoded = canonical([documents[ref], wire])
            digest = sha256(encoded).hexdigest()
            check(digest not in seen and digest not in excluded)
            seen.add(digest)
            ids[sid] = None
            payloads.append(encoded)
        check(len(ids) == pins.count)
    except (Invalid, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("Rejected evaluation shard") from None
    return Plan(tuple(ids), tuple(payloads))


def verify_completion(plan: Plan, traces):
    """Check pairing, initial wire equality, attempt budget and absence of model calls."""
    expected = {i: (arm, wire) for i, arm, _, wire, _ in plan.jobs()}
    scopes = set()
    for row in traces:
        index = row["index"]
        check(type(index) is int and index in expected)
        arm, wire = expected.pop(index)
        check(arm == row["arm"] and row["mock"] is False and row["invocations"] == 0)
        check(row["fixture"] and row["fixture"] not in scopes)
        scopes.add(row["fixture"])
        calls = row["calls"]
        check(isinstance(calls, list) and 1 <= len(calls) <= 2 and canonical(wire) == canonical(calls[0]))
        if len(calls) == 2:
            check(all(calls[1][k] == wire[k] for k in ("method", "path", "headers")))
    check(not expected)
    return len(scopes)
