"""
Audit trail endpoints — FEAT-037.

GET /api/v1/audit                   — List audit events (paginated)
GET /api/v1/audit/{correlation_id}  — Audit trail for a specific request

Audit events are immutable — no write endpoints.
"""

import uuid
from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.scope import scope_of
from app.models.recovery import AuditEvent

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.get("/audit", summary="List audit events")
async def list_audit_events(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    event_type: str | None = None,
    correlation_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
):
    q = (
        select(AuditEvent).filter_by(**scope_of(db)).where(AuditEvent.event_type.not_in(["PATTERN_MERGED", "PATTERN_SPLIT", "PATTERN_ADMIN_CREATED", "ACCOUNT_CREATED", "SCOPE_GRANTED", "SCOPE_REVOKED"]))
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
        .offset(offset)
        .limit(limit)
    )
    if correlation_id:
        q = q.where(AuditEvent.correlation_id == correlation_id)
    if event_type:
        q = q.where(AuditEvent.event_type == event_type.upper())

    result = await db.execute(q)
    events = result.scalars().all()
    return [_format_event(e) for e in events]


@router.get(
    "/audit/correlation/{correlation_id}",
    summary="Get full audit trail for a request",
)
async def get_audit_trail(
    correlation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(AuditEvent).filter_by(**scope_of(db)).where(AuditEvent.event_type.not_in(["PATTERN_MERGED", "PATTERN_SPLIT", "PATTERN_ADMIN_CREATED", "ACCOUNT_CREATED", "SCOPE_GRANTED", "SCOPE_REVOKED"]))
        .where(AuditEvent.correlation_id == correlation_id)
        .order_by(AuditEvent.created_at.asc())
    )
    events = result.scalars().all()
    return {
        "correlation_id": str(correlation_id),
        "event_count": len(events),
        "events": [_format_event(e) for e in events],
    }


def _format_event(e: AuditEvent) -> dict:
    return {
        "id": str(e.id),
        "event_type": e.event_type,
        "correlation_id": str(e.correlation_id),
        "candidate_id": str(e.candidate_id) if e.candidate_id else None,
        "recovery_case_id": str(e.recovery_case_id) if e.recovery_case_id else None,
        "policy_decision": e.policy_decision,
        "safety_decision": e.safety_decision,
        "detail": {k: v for k, v in (e.detail or {}).items() if k != "binding"},
        "actor_id": str(e.actor_id) if e.actor_id else None,
        "created_at": e.created_at.isoformat(),
    }
