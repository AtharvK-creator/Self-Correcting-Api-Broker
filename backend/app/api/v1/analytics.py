"""
Analytics summary endpoint.

GET /api/v1/analytics/summary
"""

import structlog
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.scope import scope_of
from app.models.events import RequestEvent, FailureEvent
from app.models.recovery import RecoveryAttempt

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.get("/analytics/summary", summary="Get analytics summary")
async def analytics_summary(db: AsyncSession = Depends(get_db)):
    # Total requests
    total_requests_result = await db.execute(select(func.count(RequestEvent.id)).filter_by(**scope_of(db)))
    total_requests = total_requests_result.scalar() or 0

    # Successful requests
    success_result = await db.execute(
        select(func.count(RequestEvent.id)).filter_by(**scope_of(db)).where(RequestEvent.is_success == True)
    )
    total_success = success_result.scalar() or 0

    # Total failures
    total_failures_result = await db.execute(select(func.count(FailureEvent.id)).filter_by(**scope_of(db)))
    total_failures = total_failures_result.scalar() or 0

    # Recovery attempts
    recovery_result = await db.execute(select(func.count(RecoveryAttempt.id)).filter_by(**scope_of(db)))
    total_recoveries = recovery_result.scalar() or 0

    # Successful recoveries
    recovered_result = await db.execute(
        select(func.count(RecoveryAttempt.id)).filter_by(**scope_of(db)).where(RecoveryAttempt.outcome == "SUCCESS")
    )
    total_recovered = recovered_result.scalar() or 0

    # LLM invocations
    llm_result = await db.execute(
        select(func.count(RecoveryAttempt.id)).filter_by(**scope_of(db)).where(RecoveryAttempt.llm_invoked == True)
    )
    total_llm = llm_result.scalar() or 0

    return {
        "total_requests": total_requests,
        "total_success": total_success,
        "total_failures": total_failures,
        "success_rate": round(total_success / total_requests, 4) if total_requests > 0 else None,
        "total_recovery_attempts": total_recoveries,
        "total_recovered": total_recovered,
        "recovery_rate": round(total_recovered / total_failures, 4) if total_failures > 0 else None,
        "llm_invocations": total_llm,
        "llm_escalation_rate": round(total_llm / total_failures, 4) if total_failures > 0 else None,
    }


@router.get("/analytics/operations")
async def operations(db: AsyncSession = Depends(get_db)):
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import and_
    from app.config import get_settings
    from app.models.recovery import ApprovalRequest, CorrectionCandidate
    scope = scope_of(db)
    settings = get_settings()
    now = datetime.now(timezone.utc)
    r, a, c = RequestEvent, RecoveryAttempt, CorrectionCandidate
    calls = (await db.execute(select(
        func.count().label("dispatches"),
        func.count().filter(r.attempt_number == 1).label("originals"),
        func.count().filter(r.attempt_number == 1, r.is_success.is_(True)).label("first_success"),
        func.count().filter(r.attempt_number == 1, r.is_success.is_(False)).label("first_failed"),
        func.count().filter(r.attempt_number == 1, r.is_success.is_(None)).label("pending")
    ).select_from(r).filter_by(**scope))).mappings().one()
    finished = a.outcome.in_(["SUCCESS", "FAILURE", "TERMINAL_FAILURE", "REJECTED"])
    wins = a.outcome == "SUCCESS"
    attempts = (await db.execute(select(
        func.count().label("recoveries"),
        func.count().filter(finished).label("resolved"),
        func.count().filter(wins).label("recovered"),
        func.count().filter(wins, c.provenance == "DETERMINISTIC").label("deterministic"),
        func.count().filter(wins, c.provenance == "LLM").label("model_selected"),
        func.count().filter(a.llm_invoked.is_(True)).label("escalated"),
        func.count().filter(a.outcome == "DISPATCH_RESERVED").label("uncertain")
    ).select_from(a).outerjoin(c, and_(a.selected_candidate_id == c.id,
        a.application_id == c.application_id, a.environment_id == c.environment_id,
        c.correlation_id == a.correlation_id)).where(a.application_id == scope["application_id"],
                                                   a.environment_id == scope["environment_id"]))).mappings().one()
    rejected = (await db.execute(select(
        func.count().filter(c.was_rejected.is_(True)).label("rejected"),
        func.count().filter(c.safety_passed.is_(False)).label("unsafe")
    ).select_from(c).filter_by(**scope))).mappings().one()
    reviews = await db.scalar(select(func.count(ApprovalRequest.id)).filter_by(**scope, status="PENDING")
        .where(ApprovalRequest.created_at >= now - timedelta(seconds=settings.approval_ttl_seconds)))
    from app.api.v1.operations import counts
    return {**calls, **attempts, **rejected, **await counts(db), "reviews": reviews, "measured_at": now}


@router.get("/settings")
async def settings_summary(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import text
    from app.config import get_settings
    s = get_settings()
    embeddings = None
    if db.get_bind().dialect.name == "postgresql" and await db.scalar(
            text("SELECT to_regclass('public.scap_embedding_status') IS NOT NULL")):
        embeddings = (await db.execute(text('''
            SELECT count(*) AS nodes, count(*) FILTER (WHERE is_stale) AS stale,
                   count(DISTINCT space_id) FILTER (WHERE NOT is_stale) AS spaces,
                   max(generated_at) AS latest FROM scap_embedding_status
            WHERE application_id=:application_id AND environment_id=:environment_id
        '''), scope_of(db))).mappings().one()
    return dict(embeddings=embeddings, provider=s.llm_provider, llm_enabled=s.llm_enabled,
                confidence_threshold=s.confidence_threshold, minimum_evidence=s.min_evidence_count,
                dispatches=s.dispatches_per_minute, recoveries=s.recoveries_per_minute,
                model_calls=s.model_calls_per_minute, approval_seconds=s.approval_ttl_seconds,
                timeout_seconds=s.upstream_timeout_seconds, tls_verified=s.upstream_verify_tls)
