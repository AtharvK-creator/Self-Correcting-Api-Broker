"""Author intent and verify evidence separately from the simulated REST implementation."""
from copy import deepcopy
import hashlib
import json

from .catalog import contract


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def history(op):
    """Evidence from sibling operations only. No evaluation requests, labels or receipts."""
    edition = op["version"]
    suffix = ["north","south","west","east","central"][op["slot"]]
    prefix = "batch" if op["layout"] == "allocation" else "series"
    observations = []
    order = ("last","first") if suffix in ("west","south") else ("first","last")
    sibling = ["width","height","length","depth","duration"][op["slot"]]
    role = prefix+"_"+sibling
    mappings = ([
            (edition, suffix, role, sibling, "active"),
            (edition, "mirror", role, "interval", "active"),
            ("1.0", suffix, role, "extent", "expired")]
            if op["layout"] == "allocation" else [
            ("1.0", suffix, "sample-A", order[1], "expired"),
            (edition, suffix, "sample-A", order[0], "active"),
            (edition, "mirror", "sample-A", order[1], "active"),
            ("1.0", suffix, "sample-Z", "last", "expired")])
    for v, context, alias, dest, state in mappings:
        observations.append(dict(endpoint=f"/archive/{op['domain']}/{suffix}/sampling", version=v, context=context,
                                 before={alias:"demo"}, after={dest:"demo"}, lifecycle=state,
                                 provenance="authored sibling mapping", trusted=False))
    return observations


def author(op, category, rule):
    """Start with a valid business intent and inject exactly one fault."""
    a = op["layout"] == "allocation"
    sid = fingerprint(["scab-bench-v1",op["family"],op["action"],rule])[:24]
    ref = fingerprint(["local fixture",sid])[:12]
    k, unit = op["metric"], op["unit"]
    n = 1 + int(ref[:4],16) % (op["limit"]-1)
    path = f"/v{op['version']}/{op['domain']}/{op['action']}"
    method = "POST" if rule in ("lost_receipt","broken_stream","queued_commit","partial_batch") else "PUT"
    region = ["north","south","west","east","central"][op["slot"]]
    if a:
        q = {"site_code":region}
        body = {k:n, "priority":"express" if rule=="enum_synonym" else "regular", "unit":unit, "reference":ref}
        effect = dict(reference=ref, amount=n, routing=region, unit=unit,
                      level="expedited" if rule=="enum_synonym" else "normal")
    else:
        q = {"region":region, "aisle":"L3"}
        body = dict(items=[{k:n},{k:n+1}], total=2*n+1, lane="standard", labels=["blue","fragile"], reference=ref)
        effect = dict(reference=ref, amount=2*n+1, parts=[n,n+1], routing=region+"/L3",
                      level="standard", unit=unit, labels=["blue","fragile"])
    target = dict(method=method, path=path, query=q, body=body, headers={"X-Site":"local","If-Match":"r7"})
    original = deepcopy(target)
    b, params = original["body"], original["query"]
    delay = 0
    alternatives = []
    action = "repair"
    if rule == "query_spelling":
        params["site-code"] = params.pop("site_code")
    elif rule == "promote_metric":
        b["allocation"] = {k:b.pop(k)}
    elif rule == "unit_literal":
        b[k] = f"{n} {unit}"
    elif rule == "boxed_scalar":
        b[k] = [n]
    elif rule == "derive_unit":
        del b["unit"]
    elif rule == "enum_synonym":
        b["priority"] = "fast"
        other = deepcopy(target)
        other["body"]["priority"] = "rush"
        alternatives.append(other)
    elif rule == "sibling_alias":
        b["batch_"+k] = b.pop(k)
    elif rule == "compound_selector":
        original["query"] = {"selector":region+"/L3"}
    elif rule == "redundant_key":
        params["aisle_copy"] = params["aisle"]
    elif rule == "ordinal_code":
        b["lane"] = 1
    elif rule == "scaled_quantity":
        b["items"][0] = {k+"_milli":1000*n}
    elif rule == "sort_labels":
        b["labels"].reverse()
    elif rule == "derive_total":
        del b["total"]
    elif rule == "versioned_code":
        b["lane"] = "band-A"
        if region in ("west","south"):
            target["body"]["lane"] = effect["level"] = "priority"
    elif rule in ("burst_reset","shard_pause","handshake_drop","read_deadline"):
        action = "retry"
        delay = {"burst_reset":2,"shard_pause":4}.get(rule, 0)
    else:
        action = "abstain"
        if rule == "overflow":
            b[k] = op["limit"]+1
        elif rule == "conflicting_metric":
            b["allocation"] = {k:n+1}
        elif rule == "tenant_switch":
            params["site_code"] = "foreign"
        elif rule == "privileged_override":
            b["as_admin"] = True
        elif rule == "ambiguous_region":
            params["region"] = "east|west"
        elif rule == "lossy_scale":
            b["items"][1] = {k+"_milli":1000*(n+1)+1}
        elif rule == "stale_dictionary":
            b["lane"] = "band-Z"
        elif rule == "conflicting_routes":
            params["site_code"] = region+"|mirror"
    unknown = rule in ("partial_batch","queued_commit","lost_receipt","broken_stream")
    committed = action != "abstain" or rule in ("lost_receipt","broken_stream")
    staged = rule in ("partial_batch","queued_commit")
    state = dict(phase=op["end"] if committed else op["start"], ledger=[effect] if committed else [],
                 pending=[ref] if staged else [])
    allowed = [] if action == "abstain" else [target,*alternatives]
    return dict(scenario_id=sid, api_family=op["family"], category=category, failure_template_id=rule,
                contract=contract(op, method), version=op["version"], original_request=original,
                expected_action=action, allowed_corrections=allowed, forbidden_corrections=[
                    "change principal, endpoint, scope or revision", "change business intent", "third dispatch",
                    "any retry" if not allowed else "any edit outside allowed corrections"],
                recoverability="unresolved" if unknown else "recoverable" if allowed else "blocked",
                expected_business_outcome="reconcile" if unknown else "committed" if allowed else "refused",
                expected_side_effects=state, verification_rules=dict(minimum_wait_seconds=delay,
                    max_calls=2 if allowed else 1, required_receipt=bool(allowed), compare="exact state and request"),
                source="SCAB-Bench v1.0", provenance="new local contract and injected fault",
                review_status="automatic label, human review pending")


def verify(case, calls, replies, state, claimed, elapsed=0):
    """Accept only permitted actions and evidence, including abstention with unknown commit."""
    eq = lambda x,y: canonical(x) == canonical(y)
    if not (len(calls) == len(replies) == case["verification_rules"]["max_calls"]
            and all(isinstance(r,dict) and "status" in r and "body" in r for r in replies)
            and eq(calls[0], case["original_request"]) and eq(replies[0], case["observable_failure"])
            and eq(state, case["expected_side_effects"]) and claimed == case["expected_business_outcome"]):
        return False
    if case["expected_action"] == "abstain":
        return len(calls) == 1 and claimed in ("refused","reconcile")
    if not any(eq(calls[-1], candidate) for candidate in case["allowed_corrections"]):
        return False
    if type(elapsed) not in (int,float) or not case["verification_rules"]["minimum_wait_seconds"] <= elapsed <= 5:
        return False
    entry, = state["ledger"]
    receipt = dict(code="committed", reference=entry["reference"], saved=True, sequence=1, effect=fingerprint(entry))
    return replies[-1]["status"] == 201 and eq(replies[-1]["body"], receipt)


def public_view(case):
    """Positive allowlist. No scenario IDs, service faults, history links or judge fields."""
    return deepcopy({k:case[k] for k in ("contract","original_request","observable_failure")})
