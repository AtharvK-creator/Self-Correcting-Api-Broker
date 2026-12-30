"""Read-only projections for the graph inspector and correlation timeline."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, and_, cast, func, or_, select, tuple_

from app.models.events import FailureEvent as F, FailurePattern as P, RequestEvent as R
from app.models.graph import GraphEdge as E, GraphNode as N
from app.models.recovery import (
    ApprovalRequest, AuditEvent, ModelRun, CorrectionCandidate as C, RecoveryAttempt as A, RecoveryCase as K,
)
from app.models.registry import Api
from app.failures.fingerprint import safe_field


def scoped(model, scope):
    return and_(*(getattr(model, key) == value for key, value in scope.items()))


async def evidence(db, scope, edges):
    if not edges:
        return
    keys = [(UUID(e["source"]), UUID(e["target"]), e["edge_type"]) for e in edges]
    rows = await db.scalars(select(E).filter_by(**scope).where(
        tuple_(E.source_node_id, E.target_node_id, E.edge_type).in_(keys)))
    index = {(e.source_node_id, e.target_node_id, e.edge_type): e for e in rows}
    for item, key in zip(edges, keys):
        if e := index.get(key):
            source = (e.provenance or {}).get("source")
            item.update(id=str(e.id), confidence=e.confidence, verification=e.verification_status,
                        origin=source if source in ("broker", "catalog_import", "operator") else "unknown",
                        created_at=e.created_at.isoformat())


async def inspect_node(db, scope, node_id):
    node = await db.scalar(select(N).filter_by(**scope, id=node_id))
    if not node:
        raise HTTPException(404, "Graph node not found")
    events = select(R.id).filter_by(**scope)
    cases = select(K).filter_by(**scope)
    patterns = select(P.id).filter_by(**scope, graph_node_id=node_id)
    if node.node_type == "APPLICATION":
        pass
    elif node.node_type == "API":
        try:
            api_id = UUID(node.external_id)
        except ValueError:
            api_id = None
        events = events.where(R.api_id == api_id, R.api_id.is_not(None))
        cases = cases.where(K.api_id == api_id, K.api_id.is_not(None))
    elif node.node_type == "RECOVERY_CASE":
        cases = cases.where(K.graph_node_id == node_id)
        events = events.where(R.correlation_id.in_(select(A.correlation_id).filter_by(**scope).where(
            A.recovery_case_id.in_(cases.with_only_columns(K.id)))))
    else:
        if node.node_type == "ENDPOINT":
            targets = select(E.target_node_id).filter_by(**scope, source_node_id=node_id, edge_type="AFFECTS")
            patterns = select(P.id).filter_by(**scope).where(P.graph_node_id.in_(targets))
            parents = select(N.external_id).join(E, E.source_node_id == N.id).where(
                scoped(N, scope), scoped(E, scope), N.node_type == "API",
                E.target_node_id == node_id, E.edge_type == "HAS_ENDPOINT")
            events = events.where(cast(R.api_id, String).in_(parents),
                                  R.method == node.attributes.get("method"), R.url == node.attributes.get("path"))
        else:
            if node.node_type == "ERROR_TYPE":
                patterns = select(P.id).filter_by(**scope, failure_class=node.external_id)
            events = events.where(R.id.in_(select(F.request_event_id).filter_by(**scope).where(
                F.failure_pattern_id.in_(patterns))))
        cases = cases.where(K.failure_pattern_id.in_(patterns))

    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today - timedelta(days=6), datetime.min.time(), tzinfo=timezone.utc)
    day = func.date(func.timezone("UTC", F.created_at)) if db.get_bind().dialect.name == "postgresql" else func.date(F.created_at)
    counts = {str(d): n for d, n in await db.execute(select(day, func.count()).where(
        scoped(F, scope), F.request_event_id.in_(events), F.created_at >= start).group_by(day))}
    recent = await db.execute(select(R.correlation_id, R.created_at, R.method, R.http_status, R.attempt_number)
                              .where(scoped(R, scope), R.id.in_(events)).order_by(R.created_at.desc(), R.id).limit(8))
    linked = await db.scalars(cases.order_by(K.created_at.desc(), K.id).limit(10))
    return dict(created_at=node.created_at,
                days=[dict(date=str(d), count=counts.get(str(d), 0))
                      for d in (start.date() + timedelta(days=i) for i in range(7))],
                cases=[dict(id=k.id, node=k.graph_node_id, maturity=k.maturity, confidence=k.confidence,
                            source=k.source, reuse=k.reuse_count) for k in linked],
                recent=[dict(row) for row in recent.mappings()])


async def history(db, scope, q, failure_class, hours, confidence, corrections, offset):
    query = (select(R.id.label("request_id"), R.correlation_id, R.created_at, R.method, R.http_status, R.upstream_latency_ms,
                    Api.name, F.failure_class, F.failure_pattern_id, P.graph_node_id, A.outcome, R.is_success)
             .select_from(R).where(scoped(R, scope), R.attempt_number == 1)
             .outerjoin(Api, and_(Api.id == R.api_id, scoped(Api, scope)))
             .outerjoin(F, and_(F.request_event_id == R.id, scoped(F, scope)))
             .outerjoin(P, and_(P.id == F.failure_pattern_id, scoped(P, scope)))
             .outerjoin(A, and_(A.correlation_id == R.correlation_id, scoped(A, scope))))
    candidate = select(C.correlation_id).filter_by(**scope)
    if corrections:
        query = query.where(A.id.is_not(None))
    if hours:
        query = query.where(R.created_at >= datetime.now(timezone.utc) - timedelta(hours=hours))
    if failure_class:
        query = query.where(F.failure_class == failure_class)
    if confidence:
        query = query.where(R.correlation_id.in_(candidate.where(C.confidence >= confidence)))
    if q:
        def match(col):
            return col.icontains(q, autoescape=True)

        query = query.where(or_(match(Api.name), match(F.failure_class), match(A.outcome),
                                match(cast(R.correlation_id, String)), match(cast(F.failure_pattern_id, String)),
                                R.correlation_id.in_(candidate.where(match(C.action_type)))))
    rows = (await db.execute(query.order_by(R.created_at.desc(), R.id).offset(offset).limit(21))).mappings().all()
    return dict(items=[dict(row) for row in rows[:20]], more=len(rows) > 20)


CHECKS = {"policy_tier", "action_type_safe", "no_secrets_in_changes", "no_host_change",
          "url_host_valid", "idempotency", "retry_budget"}


async def execution(db, scope, correlation):
    def query(model):
        return select(model).filter_by(**scope, correlation_id=correlation)

    requests = (await db.scalars(query(R).order_by(R.attempt_number).limit(2))).all()
    if not requests:
        raise HTTPException(404, "Execution not found")
    first = requests[0]
    model = await db.scalar(query(ModelRun).order_by(ModelRun.created_at.desc()).limit(1))
    attempt = await db.scalar(query(A))
    failures = {f.request_event_id: f for f in await db.scalars(query(F).where(
        F.request_event_id.in_([r.id for r in requests])))}
    pattern_ids = {f.failure_pattern_id for f in failures.values() if f.failure_pattern_id}
    nodes = dict((await db.execute(select(P.id, P.graph_node_id).filter_by(**scope)
                  .where(P.id.in_(pattern_ids)))).all()) if pattern_ids else {}
    audits = (await db.scalars(query(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id).limit(101))).all()
    approvals = {}
    for approval in await db.scalars(query(ApprovalRequest).order_by(
            ApprovalRequest.created_at.desc(), ApprovalRequest.id).limit(100)):
        approvals.setdefault(approval.candidate_id, approval.status)
    required = {a.candidate_id for a in audits if a.event_type == "APPROVAL_REQUIRED"}
    candidates = []
    selected = attempt.selected_candidate_id if attempt else None
    rows = await db.scalars(query(C).order_by((C.id == selected).desc(), C.created_at, C.id).limit(51))
    for c in rows:
        # Raw changes, provider text, URLs and safety details may contain credentials.
        checks = (c.safety_detail or {}).get("checks", [])
        blocked = [x["check"] for x in checks if isinstance(x, dict)
                   and x.get("passed") is False and x.get("check") in CHECKS]
        edits = [dict(field=x["field"], target=x.get("rename_to"), location=x.get("location", "body"))
                 for x in (c.changes or []) if isinstance(x, dict) and safe_field(x.get("field"))
                 and x.get("location", "body") in ("query", "body")
                 and (x.get("rename_to") is None or safe_field(x["rename_to"]))]
        candidates.append(dict(id=c.id, edits=edits, action=c.action_type, confidence=c.confidence, policy=c.policy_tier,
                               passed=[x["check"] for x in checks if isinstance(x, dict)
                                       and x.get("passed") is True and x.get("check") in CHECKS],
                               signals={k:v for k,v in (c.source_detail or {}).get("signals", {}).items()
                                        if k in {"historical_success", "schema_compatibility", "graph_similarity",
                                                 "provenance_quality", "failure_match"} and type(v) in (int, float)},
                               source=c.provenance, rank=c.rank_score, selected=c.id == selected,
                               safety=c.safety_passed, blocked=blocked, executed=c.was_executed,
                               approval=approvals.get(c.id, "REQUIRED" if c.id in required else None)))
    case = None
    if attempt and attempt.recovery_case_id:
        case = await db.scalar(select(K).filter_by(**scope, id=attempt.recovery_case_id))
    mode = (first.request_context or {}).get("broker_mode")
    return dict(
        correlation_id=correlation, broker_mode=mode if mode in ("auto", "manual", "disabled", "other") else None,
        requests=[dict(id=r.id, number=r.attempt_number, method=r.method, status=r.http_status,
                       verification=(r.request_context or {}).get("verification"),
                       success=r.is_success, latency=r.upstream_latency_ms, created_at=r.created_at,
                       failure=f.failure_class if (f := failures.get(r.id)) else None,
                       node=nodes.get(f.failure_pattern_id) if f else None, pattern=f.failure_pattern_id if f else None) for r in requests],
        model=dict(cost=model.estimated_cost_usd, provider=model.provider, name=model.model, successful=model.was_successful,
                   tokens=(model.prompt_tokens or 0) + (model.completion_tokens or 0)) if model else None,
        attempt=dict(id=attempt.id, deterministic=attempt.deterministic_sufficient, outcome=attempt.outcome, llm=attempt.llm_invoked, started=attempt.created_at,
                     completed=attempt.completed_at, case=attempt.recovery_case_id,
                     maturity=case.maturity if case else None) if attempt else None,
        candidates=candidates[:50], truncated=len(candidates) > 50 or len(audits) > 100,
        audit=[dict(id=a.id, event=a.event_type, created_at=a.created_at) for a in audits[:100]])

