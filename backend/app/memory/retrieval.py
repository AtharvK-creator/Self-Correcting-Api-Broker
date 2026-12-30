"""Scoped adjacent patterns provide suggestions, never transferable success counts."""
from sqlalchemy import select, text

from app.models.events import FailurePattern
from app.models.graph import GraphEdge
from app.models.recovery import RecoveryCase


def operation(action, changes):
    # The model and the schema rule can spell the same edit with different optional keys.
    if action == "retry_after":
        return (action,)
    return action, tuple(sorted((c.get("location", "body"), c.get("field"), c.get("rename_to"))
                                for c in changes))


async def retired(db, scope, pattern_id, version):
    rows = await db.scalars(select(RecoveryCase.correction).filter_by(
        **scope, failure_pattern_id=pattern_id, version_id=version, maturity="DEPRECATED"))
    return {operation(r.get("type"), r.get("changes", [])) for r in rows}


async def neighbors(db, scope, pattern, version, search, *, source=None, applicable=None):
    """Use current version, exact endpoint, class and response status as hard boundaries."""
    if (pattern.application_id != scope["application_id"] or pattern.environment_id != scope["environment_id"]
            or not version or not pattern.endpoint_id or pattern.status != "ACTIVE"
            or not pattern.fingerprint.startswith("fp_v1_") or pattern.attributes.get("historical")):
        return []
    p, c, e = FailurePattern, RecoveryCase, GraphEdge
    query = (select(c, p.graph_node_id, e.confidence, e.evidence_count).join(p, p.id == c.failure_pattern_id)
             .join(e, (e.source_node_id == p.graph_node_id) & (e.target_node_id == c.graph_node_id))
             .where(p.id != pattern.id, p.status == "ACTIVE", p.api_id == pattern.api_id,
                    p.endpoint_id == pattern.endpoint_id, p.failure_class == pattern.failure_class,
                    p.http_status == pattern.http_status, p.fingerprint.startswith("fp_v1_"),
                    p.attributes["historical"].as_boolean().is_(False),
                    c.version_id == version, c.api_id == pattern.api_id, c.maturity == "ESTABLISHED",
                    e.edge_type == "RESOLVED_BY", e.verification_status.in_(["OBSERVED", "VERIFIED"])))
    for model in (p, c, e):
        query = query.where(model.application_id == scope["application_id"],
                            model.environment_id == scope["environment_id"])
    if source:
        query = query.where(c.id == source)
    rows = (await db.execute(query.order_by(c.confidence.desc(), c.id).limit(32))).all()
    if applicable:
        rows = [row for row in rows if applicable(row[0])]
    if not rows:
        return []
    scores = {}
    if not source:
        try:
            async with db.begin_nested():
                if db.get_bind().dialect.name == "postgresql":
                    previous = await db.scalar(text("SHOW statement_timeout"))
                    await db.execute(text("SET LOCAL statement_timeout='500ms'"))
                hits = await search.search_by_node_id(pattern.graph_node_id, node_type="FAILURE_PATTERN",
                                                      limit=16, min_similarity=0.8)
                if db.get_bind().dialect.name == "postgresql":
                    await db.execute(text("SELECT set_config('statement_timeout', :value, true)"), {"value": previous})
                scores = {hit.node_id: hit.cosine_similarity for hit in hits}
        except Exception:
            # A failed optional query rolls back to the savepoint. Structural retrieval remains usable.
            scores = {}
    if not applicable:
        ranked = [(case, scores.get(node, 0.0)) for case, node, _, _ in rows]
        return sorted(ranked, key=lambda item: -item[1])[:3]

    # Rank only applicable edits. Shrink sparse edge evidence and reserve half
    # the score for comparable vectors. Never transfer successes to a new pattern.
    distinct = {}
    for case, node, confidence, count in rows:
        support = min(case.success_count, count)
        reliability = support / (support + case.failure_count + 2)
        structural = max(0.0, min(1.0, confidence)) * reliability
        score = (structural + scores.get(node, 0.0)) / 2
        key = operation(case.correction["type"], case.correction["changes"])
        if key not in distinct or score > distinct[key][1]:
            distinct[key] = case, score
    return sorted(distinct.values(), key=lambda item: -item[1])[:3]
