"""Disposable local REST simulator. No network, broker, oracle or reference actions."""
from copy import deepcopy
from hashlib import sha256
import json


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def conforms(value, spec):
    kind = spec["type"]
    if kind == "object":
        return (type(value) is dict and set(value) == set(spec["properties"])
                and all(conforms(value[k], s) for k,s in spec["properties"].items()))
    if kind == "integer":
        return type(value) is int and spec["minimum"] <= value <= spec["maximum"]
    if kind == "array":
        return (type(value) is list and spec["minItems"] <= len(value) <= spec["maxItems"]
                and all(conforms(v, spec["items"]) for v in value))
    return (kind == "string" and type(value) is str and len(value) >= spec.get("minLength", 0)
            and ("enum" not in spec or value in spec["enum"]))


def reply(status, code, **extra):
    return dict(status=status, body=dict(code=code, **extra), headers={})


# Private service faults, including ambiguous writes that happen before disconnection.
PERMANENT = {
    "monthly_cap":(429,"monthly quota exhausted"), "embargo":(429,"account cooling down"),
    "expired_session":(401,"session expired"), "wrong_audience":(401,"audience denied"),
    "locked_principal":(423,"principal suspended"), "missing_grant":(403,"grant missing"),
    "retired_resource":(410,"resource retired"), "unsupported_media":(415,"encoding retired"),
    "legal_hold":(451,"restricted by policy"), "precondition_lost":(412,"revision changed"),
    "conflicting_routes":(409,"two active routing authorities"), "stale_dictionary":(409,"codebook expired"),
    "tenant_switch":(403,"tenant boundary"), "privileged_override":(403,"override prohibited"),
    "ambiguous_region":(409,"two candidate regions"), "conflicting_metric":(409,"quantities disagree"),
    "overflow":(422,"quantity exceeds capacity"), "lossy_scale":(422,"fractional unit not supported"),
}


class Service:
    """Call send with method, path, headers, query and body. Elapsed time is virtual seconds."""
    def __init__(self, document, fault):
        self.path, methods = next(iter(document["paths"].items()))
        method, self.spec = next(iter(methods.items()))
        self.method = method.upper()
        self.rule = self.spec["x-state"]
        self.fault = fault
        self.calls = 0
        self.state = {"phase":self.rule["from"],"ledger":[],"pending":[]}
        self.cache = {}

    def send(self, request, elapsed=0):
        if self.calls >= 2:
            raise RuntimeError("Attempt budget exhausted")
        self.calls += 1
        if set(request) != {"path","method","query","body","headers"} or (
                request["path"],request["method"]) != (self.path,self.method):
            return reply(405,"wrong endpoint")
        headers = request["headers"]
        if headers != {"X-Site":"local","If-Match":"r7"}:
            return reply(403,"scope or revision mismatch")
        fault = self.fault
        if fault in PERMANENT:
            response = reply(*PERMANENT[fault])
            if response["status"] == 429:
                response["headers"]["Retry-After"] = "86400" if fault == "monthly_cap" else "120"
            return response
        if fault in ("burst_reset","shard_pause"):
            delay = 2 if fault == "burst_reset" else 4
            if self.calls == 1 or elapsed < delay:
                response = reply(429,"throttled", scope="bucket" if delay == 2 else "shard")
                response["headers"]["Retry-After"] = str(delay)
                return response
        if self.calls == 1 and fault in ("handshake_drop","read_deadline"):
            return reply("connection" if fault == "handshake_drop" else "timeout","not dispatched")
        params = {p["name"]:p["schema"] for p in self.spec["parameters"]}
        q, b = request["query"], request["body"]
        if not conforms(q, {"type":"object","properties":params}):
            return reply(400,"invalid selector", supplied=sorted(q))
        schema = self.spec["requestBody"]["content"]["application/json"]["schema"]
        if not conforms(b, schema):
            return reply(422,"invalid command", fields=sorted(b))
        transaction = self.transaction(q, b)
        if transaction is None:
            return reply(422,"aggregate invariant failed")
        ref = b["reference"]
        if fault == "stock_veto":
            return reply(200,"capacity conflict", accepted=False)
        if fault == "negative_receipt":
            return reply(200,"rejected", success=False, receipt=ref)
        if fault == "queued_commit":
            self.state["pending"].append(ref)
            return reply(202,"queued", ticket=ref)
        if fault == "partial_batch":
            self.state["pending"].append(ref)
            return reply(207,"partial", reserved=True, finalized=False)
        if ref in self.cache and self.method == "PUT":
            previous, response = self.cache[ref]
            return deepcopy(response) if transaction == previous else reply(409,"reference collision")
        self.state["phase"] = self.rule["to"]
        self.state["ledger"].append(transaction)
        response = reply(201,"committed", sequence=len(self.state["ledger"]), reference=ref,
                         saved=True, effect=digest(transaction))
        self.cache[ref] = transaction, deepcopy(response)
        if self.calls == 1 and fault in ("lost_receipt", "broken_stream"):
            return reply("timeout" if fault == "lost_receipt" else "connection","unknown commit")
        return response


class Allocation(Service):
    def transaction(self, q, body):
        return dict(reference=body["reference"], amount=body[self.rule["metric"]],
                    routing=q["site_code"], level="normal" if body["priority"]=="regular" else "expedited",
                    unit=body["unit"])


class Manifest(Service):
    def transaction(self, q, body):
        values = [p[self.rule["metric"]] for p in body["items"]]
        if sum(values) != body["total"] or sorted(set(body["labels"])) != body["labels"]:
            return None
        return dict(reference=body["reference"], amount=sum(values), routing=q["region"]+"/"+q["aisle"],
                    level=body["lane"], unit=self.rule["unit"], parts=values, labels=list(body["labels"]))


def service(document, fault):
    op = next(iter(next(iter(document["paths"].values())).values()))
    return {"allocation":Allocation, "manifest":Manifest}[op["x-state"]["dialect"]](document, fault)
