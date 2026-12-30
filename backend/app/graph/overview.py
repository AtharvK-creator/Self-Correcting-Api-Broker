"""Scope-local catalog totals and clustered failure evidence."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.models.application import Environment
from app.models.events import FailureEvent, FailurePattern
from app.models.graph import GraphNode
from app.models.recovery import AuditEvent, RecoveryAttempt, RecoveryCase
from app.models.registry import Api, ApiEndpoint


async def overview(db, scope):
    # Catalog endpoints and graph endpoints can overlap. Keep their counts separate.
    apis = select(Api.id).filter_by(**scope, is_active=True)
    active = select(FailurePattern.id).filter_by(**scope, status="ACTIVE")
    totals = (await db.execute(select(
        Environment.name.label("environment"),
        select(func.count()).select_from(apis.subquery()).scalar_subquery().label("total_apis"),
        select(func.count(ApiEndpoint.id)).where(ApiEndpoint.is_active.is_(True),
            ApiEndpoint.api_id.in_(apis)).scalar_subquery().label("total_endpoints"),
        select(func.count(GraphNode.id)).filter_by(**scope, node_type="ENDPOINT")
            .scalar_subquery().label("observed_endpoints"),
        select(func.count()).select_from(active.subquery()).scalar_subquery().label("total_patterns"),
    ).where(Environment.id == scope["environment_id"],
            Environment.application_id == scope["application_id"]))).mappings().one()

    p, f = FailurePattern, FailureEvent
    by_api = select(p.failure_class, p.api_id, func.count().label("n")).filter_by(
        **scope, status="ACTIVE").group_by(p.failure_class, p.api_id).subquery()
    # Count original events once, even if the source pattern has since merged.
    now = datetime.now(timezone.utc)
    recent = select(f.failure_class, func.count().label("events")).filter_by(**scope).where(
        f.created_at.between(now - timedelta(days=1), now)).group_by(f.failure_class).subquery()
    kind = by_api.c.failure_class
    ranked = select(kind, Api.name, func.sum(by_api.c.n).over(partition_by=kind).label("total"),
                    func.row_number().over(partition_by=kind, order_by=(
                        by_api.c.n.desc(), Api.name, by_api.c.api_id)).label("rank")).select_from(
        by_api).outerjoin(Api, (Api.id == by_api.c.api_id)
                         & (Api.application_id == scope["application_id"])
                         & (Api.environment_id == scope["environment_id"])).subquery()
    rows = await db.execute(select(ranked, recent.c.events).outerjoin(
        recent, recent.c.failure_class == ranked.c.failure_class).where(ranked.c.rank <= 3)
        .order_by(ranked.c.total.desc(), ranked.c.failure_class, ranked.c.rank))
    clusters = {}
    for row in rows:
        item = clusters.setdefault(row.failure_class, dict(failure_class=row.failure_class,
            pattern_count=int(row.total), event_count_24h=row.events or 0, primary_apis=[]))
        if row.name:
            item["primary_apis"].append(row.name)
    a = RecoveryAttempt
    duration = (func.extract("epoch", a.completed_at - a.created_at) * 1000
                if db.get_bind().dialect.name == "postgresql" else
                (func.julianday(a.completed_at) - func.julianday(a.created_at)) * 86400000)
    metrics = (await db.execute(select(
        func.avg(duration).label("mean_recovery_ms"),
        func.count().filter(a.llm_invoked.is_(False)).label("without_llm"),
        func.count().filter(a.outcome.in_(["FAILURE", "TERMINAL_FAILURE"])).label("failed"),
    ).filter_by(**scope))).mappings().one()
    decisions = dict((await db.execute(select(AuditEvent.event_type, func.count()).filter_by(**scope)
        .where(AuditEvent.event_type.in_(["CANDIDATE_REJECTED", "APPROVAL_REQUIRED"]))
        .group_by(AuditEvent.event_type))).all())
    reuse = await db.scalar(select(func.sum(RecoveryCase.reuse_count)).filter_by(**scope))
    emerging = await db.scalar(select(func.count(p.id)).filter_by(**scope, status="ACTIVE").where(
        p.first_seen_at.between(now - timedelta(days=1), now)))
    return {**scope, **totals, **metrics, "clusters": list(clusters.values()),
            "blocked": decisions.get("CANDIDATE_REJECTED", 0),
            "approval_required": decisions.get("APPROVAL_REQUIRED", 0),
            "reuse": reuse or 0, "new_patterns": emerging}
