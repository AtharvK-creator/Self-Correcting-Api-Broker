"""Project unresolved dispatches from immutable reservations and attempt observations."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, case, exists, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.auth.scope import scope_of
from app.broker.contracts import Contract
from app.broker.dispatch import dispatch_available
from app.broker.upstream import execute_upstream, SSRFError, UpstreamExecutionError
from app.config import get_settings
from app.database import get_db
from app.models.events import RequestEvent as Request
from app.models.recovery import AuditEvent as Audit
from app.models.registry import Api, ApiVersion, ApiEndpoint

router = APIRouter()


def outstanding(scope):
    now = datetime.now(timezone.utc)
    cfg = get_settings()
    grace = now - timedelta(seconds=max(cfg.request_deadline_seconds, cfg.upstream_timeout_seconds) + 10)
    expiry = now - timedelta(seconds=cfg.operation_ttl_seconds)
    closed, later = aliased(Audit), aliased(Request)
    number = case((Audit.event_type == "DISPATCH_RESERVED", 1), else_=2)
    verification = Request.request_context["verification"].as_string()
    state = case((verification == "pending", case((Request.created_at < expiry, "expired"), else_="pending")),
                 else_="uncertain").label("state")
    # A verified retry resolves the earlier ambiguous transport result for the same logical request.
    confirmed = exists(select(later.id).filter_by(**scope).where(
        later.correlation_id == Audit.correlation_id, later.attempt_number == 2,
        later.request_context["verification"].as_string() == "verified"))
    resolved = exists(select(closed.id).filter_by(**scope).where(
        closed.correlation_id == Audit.correlation_id, closed.event_type == "OPERATION_RESOLVED",
        closed.detail["attempt"].as_integer() == number))
    return (select(Audit, state).filter_by(**scope).outerjoin(Request, and_(
        Request.application_id == Audit.application_id, Request.environment_id == Audit.environment_id,
        Request.correlation_id == Audit.correlation_id, Request.attempt_number == number))
        .where(Audit.event_type.in_(("DISPATCH_RESERVED", "CANDIDATE_SELECTED")), ~resolved,
               or_(and_(Request.id.is_(None), Audit.created_at < grace),
                   verification == "pending",
                   and_(verification.in_(("transport_failure", "unconfirmed", "response_schema_mismatch",
                                         "unexpected_status", "ambiguous_endpoint")), ~confirmed))))


async def counts(db):
    rows = outstanding(scope_of(db)).subquery()
    totals = dict((await db.execute(select(rows.c.state, func.count()).group_by(rows.c.state))).all())
    return dict(pending=totals.get("pending", 0), uncertain=totals.get("uncertain", 0),
                expired=totals.get("expired", 0))


def attempt(claim):
    return 1 if claim.event_type == "DISPATCH_RESERVED" else 2


@router.get("/operations")
async def list_operations(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                          db: AsyncSession = Depends(get_db)):
    query = outstanding(scope_of(db)).order_by(Audit.created_at, Audit.id).offset(offset).limit(limit)
    result = []
    for claim, state in await db.execute(query):
        rule = get_settings().verification_rules.get(claim.detail.get("version"))
        result.append(dict(id=claim.id, correlation_id=claim.correlation_id, attempt=attempt(claim),
                           created_at=claim.created_at, state=state, api_id=claim.detail.get("api_id"),
                           pollable=bool(state == "pending" and rule and rule.status_path)))
    return result


async def lock_item(db, item):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                         {"key": int.from_bytes(item.bytes[:8], "big", signed=True)})
    row = (await db.execute(outstanding(scope_of(db)).where(Audit.id == item))).first()
    if not row:
        raise HTTPException(409, "No open operation in this scope")
    return row


def log(db, claim, event, **detail):
    db.add(Audit(**scope_of(db), actor_id=db.info["actor_id"], event_type=event,
                 correlation_id=claim.correlation_id, candidate_id=claim.candidate_id,
                 detail=dict(attempt=attempt(claim), **detail)))


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["confirmed_success", "confirmed_failure", "unresolved"]
    evidence: UUID


@router.post("/operations/{item}/resolve")
async def resolve_operation(item: UUID, decision: Decision, db: AsyncSession = Depends(get_db)):
    claim, _ = await lock_item(db, item)
    if claim.actor_id == db.info["actor_id"]:
        raise HTTPException(403, "An independent operator must confirm the outcome")
    event = "OPERATION_REVIEWED" if decision.outcome == "unresolved" else "OPERATION_RESOLVED"
    log(db, claim, event, source="operator", outcome=decision.outcome, evidence=str(decision.evidence))
    await db.commit()
    return {"outcome": decision.outcome}


@router.post("/operations/{item}/poll")
async def poll_operation(item: UUID, db: AsyncSession = Depends(get_db)):
    """One operator-triggered status GET. Never follow a status URL from an upstream body."""
    claim, state = await lock_item(db, item)
    scope, cfg = scope_of(db), get_settings()
    version = claim.detail.get("version")
    rule = cfg.verification_rules.get(version)
    if state != "pending" or not rule or not rule.status_path:
        raise HTTPException(409, "Manual evidence required")
    api = await db.scalar(select(Api).join(ApiEndpoint, ApiEndpoint.api_id == Api.id)
        .join(ApiVersion, ApiVersion.endpoint_id == ApiEndpoint.id).where(
            Api.application_id == scope["application_id"], Api.environment_id == scope["environment_id"],
            Api.id == UUID(claim.detail["api_id"]), Api.is_active, ApiEndpoint.is_active,
            ApiVersion.id == UUID(version), ApiVersion.is_current, ApiVersion.deprecated_at.is_(None)))
    if not api:
        raise HTTPException(409, "API contract changed")
    since = datetime.now(timezone.utc) - timedelta(seconds=max(cfg.poll_interval_seconds, cfg.upstream_timeout_seconds + 1))
    if await db.scalar(select(Audit.id).filter_by(**scope, event_type="POLL_RESERVED",
            correlation_id=claim.correlation_id).where(Audit.created_at >= since).limit(1)):
        raise HTTPException(429, "Poll interval has not elapsed")
    if not await dispatch_available(db, scope):
        raise HTTPException(429, "Poll budget exhausted")
    log(db, claim, "POLL_RESERVED")
    await db.commit()
    path = rule.status_path.format(correlation_id=claim.correlation_id)
    outcome = "pending"
    try:
        reply = await execute_upstream(url=api.base_url.rstrip("/") + path, registered_host=api.registered_host,
            method="GET", headers={}, query_params={}, body=None, correlation_id=claim.correlation_id)
        body = reply.body
        if (reply.status_code == 200 and isinstance(body, dict)
                and body.get("correlation_id") == str(claim.correlation_id)):
            if rule.matches(body, failure=True):
                outcome = "confirmed_failure"
            elif not Contract.business_state(body) and rule.matches(body):
                outcome = "confirmed_success"
    except (SSRFError, UpstreamExecutionError):
        outcome = "unavailable"
    claim, state = await lock_item(db, item)
    if state != "pending":
        raise HTTPException(409, "Status window expired")
    log(db, claim, "OPERATION_RESOLVED" if outcome.startswith("confirmed") else "POLL_INCOMPLETE",
        source="status", outcome=outcome)
    await db.commit()
    return {"outcome": outcome}
