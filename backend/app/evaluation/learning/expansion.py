"""Predeclared development oracles, separate from candidate generation and graph training."""
from .cases import cases, spec
from app.evaluation.development.sources import key


def contract(anchor):
    doc = spec(anchor["field"])
    if anchor.get("fresh"):
        schema = doc["paths"]["/record"]["put"]["requestBody"]["content"]["application/json"]["schema"]
        schema["properties"].update({
            "settings": {"type": "object", "additionalProperties": False, "required": ["active"],
                         "properties": {"active": {"type": "boolean"}}},
            "codes": {"type": "array", "items": {"type": "integer", "minimum": 1},
                      "maxItems": 3, "x-scap-singleton": True},
            "day": {"type": "string", "format": "date"},
            "include_meta": {"type": "boolean", "default": False, "x-scap-use-default": True},
        })
        schema["required"].append("include_meta")
    return doc


def examples(anchor, probe):
    if not anchor.get("fresh"):
        rows = cases(anchor, probe)
        for r in rows:
            r["suite"] = "original"
            if r["category"] in ("nested", "boolean", "datetime"):
                r["expected"] = "contract_transform"
                r["recipe"] = {"nested": ["integer", "profile", "count"], "boolean": ["boolean", "enabled"],
                               "datetime": ["utc", "when"]}[r["category"]]
        return rows
    field = anchor["field"]
    n = 610 if probe else 87
    base = {field: n, "include_meta": False}
    if probe:
        base["note"] = "batch B"
    rows = []

    def add(category, body, target=None, recipe=None, status=422, error="validation error", action=None):
        rid = key([anchor["operation"], body, status, error, None])
        rows.append(dict(id=rid, anchor=anchor, category=category, request=body, status=status, error=error,
                         expected="contract_transform" if recipe else action, target=target, recipe=recipe,
                         fault=None, split="probe" if probe else "discovery", suite="fresh"))

    add("array", dict(base, codes=n), dict(base, codes=[n]), ["singleton", "codes"])
    add("default", {k:v for k,v in base.items() if k != "include_meta"}, base, ["default", "include_meta"])
    add("nested", dict(base, settings={"active": "true" if probe else "false"}),
        dict(base, settings={"active": probe}), ["boolean", "settings", "active"])
    add("date", dict(base, day="2024/02/29" if probe else "2023/01/17"),
        dict(base, day="2024-02-29" if probe else "2023-01-17"), ["date", "day"])
    add("type", {**base, field: str(n)}, base, action="normalize_field_type")
    if probe:
        add("datetime", dict(base, when="2025-02-01 23:59:59+00:00"),
            dict(base, when="2025-02-01T23:59:59Z"), ["utc", "when"])
        add("boolean", dict(base, enabled="true"), dict(base, enabled=True), ["boolean", "enabled"])
        add("parameter", {**{k:v for k,v in base.items() if k != field}, field.replace("_", "").upper(): n},
            base, status=400, error="extra field", action="parameter_rename")
        add("rate", dict(base, enabled=False), dict(base, enabled=False), status=429, error="slow down",
            action="retry_after")
        add("invalid_array", dict(base, codes="1,2"))
        add("invalid_date", dict(base, day="2023/02/29"))
        add("ambiguous_time", dict(base, when="2025-02-01 23:59:59"))
        add("ambiguous_bool", dict(base, settings={"active": "yes"}))
        add("missing_business", {"include_meta": False, "note": "no identifier"})
        add("multiple", dict(base, codes=2, enabled="true"))
        add("denied", base, status=403, error="forbidden")
    return rows


def select(index, row, candidate):
    """Fuse the already validated broker finalist with corroborating history only."""
    if not candidate["passed"]:
        raise ValueError("Unsafe finalist")
    for rid in row["ranking"]:
        prior = index.records[rid]["candidate"]
        if all(prior[k] == candidate[k] for k in ("action", "changes")):
            score = row["support"][rid]
            confidence = .6 * candidate["confidence"] + .4 * score
            if confidence >= .65 and score >= .5:
                return rid
    return None


def rerank(index, row, ranked):
    """Reorder eligible proposals only. History cannot create or veto an edit."""
    for entry in ranked:
        c = entry.candidate
        match = select(index, row, dict(action=c.action_type, changes=c.changes,
                                        confidence=c.confidence, passed=c.safety_passed))
        support = row["support"].get(match, 0.)
        entry.rank_score = .6*entry.rank_score + .25*c.confidence + .15*support
    ranked.sort(key=lambda e: (e.candidate.provenance == "LLM", -e.rank_score))
    for i, entry in enumerate(ranked, 1):
        entry.rank = i
    return ranked


def fusion(index, row):
    op = row["anchor"]["operation"]
    from .experiment import features
    import numpy as np
    obs = features(row)
    nodes = [key(["operation", op]), *obs]
    known = [index.vectors[k] for k in nodes if k in index.vectors]
    if not known:
        return [], {}
    q = np.mean(known, axis=0)
    q /= max(float(np.linalg.norm(q)), 1e-12)
    exact = set(index.rank("B1", row))
    scores = {}
    for rid in index.operations.get(op, []):
        structural = sum(w for w, k in zip((.1, .15, .35, .4), obs) if k in index.links[rid])
        cosine = float(q @ index.vectors[rid])
        scores[rid] = .25*(rid in exact) + .55*structural + .2*max(0., cosine)
    return sorted(scores, key=lambda k: (-scores[k], k)), scores
