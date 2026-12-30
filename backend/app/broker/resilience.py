"""Scoped circuit state and retry budgets backed by the existing append-only audit log."""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import random
import time

from fastapi import HTTPException
from sqlalchemy import func, select

from app.broker.upstream import UpstreamExecutionError
from app.config import get_settings
from app.models.recovery import AuditEvent


RECOVERY_SECONDS = 5.0


class DeadlineExceeded(UpstreamExecutionError):
    """After transport entry the remote effect is unknown, even if a late 2xx arrived."""

    def __init__(self, dispatched):
        super().__init__("Request deadline timed out")
        self.dispatched = dispatched


def bound_recovery(db):
    """Charge generation, quota waits, backoff and I/O to the same absolute window."""
    now = time.monotonic()
    deadline = db.info.setdefault("deadline", now + get_settings().request_deadline_seconds)
    # A separately authorized approval starts a new request with no live first dispatch.
    started = db.info.get("original_dispatch", now)
    db.info["deadline"] = min(deadline, started + RECOVERY_SECONDS)


def retry_after(value, now):
    if value is None:
        return 0
    value = value.strip()
    if value.isascii() and value.isdigit():
        return min(int(value), 86400) if len(value) <= 8 else 86400
    try:
        return min(86400, max(0, (parsedate_to_datetime(value) - now).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return 0


def remaining(db):
    deadline = db.info.setdefault("deadline", time.monotonic() + get_settings().request_deadline_seconds)
    return deadline - time.monotonic()


async def call(db, transport, *, original=False, **kwargs):
    budget = remaining(db)
    if budget <= 0:
        # asyncio.timeout(0) alone still lets a synchronous transport send.
        raise DeadlineExceeded(dispatched=False)
    if original:
        db.info["original_dispatch"] = time.monotonic()
    try:
        async with asyncio.timeout(budget) as timer:
            response = await transport(**kwargs)
    except TimeoutError as exc:
        raise DeadlineExceeded(dispatched=True) from exc
    # The loop may have been blocked or cancellation swallowed by transport.
    if timer.expired() or remaining(db) <= 0:
        raise DeadlineExceeded(dispatched=True)
    return response


def observe(db, scope, api_id, correlation, response):
    status = response.status_code if response else None
    unhealthy = status is None or status >= 500 or status == 429
    header = next((v for k, v in response.headers.items() if k.lower() == "retry-after"), None) if response else None
    now = datetime.now(timezone.utc)
    delay = retry_after(header, now) if unhealthy else 0
    detail = dict(api_id=str(api_id), unhealthy=unhealthy, retry_after=delay)
    db.add(AuditEvent(**scope, actor_id=db.info.get("actor_id"), correlation_id=correlation,
                      event_type="UPSTREAM_RESULT", detail=detail, created_at=now))
    return delay


async def history(db, scope, api_id):
    config = get_settings()
    rows = (await db.scalars(select(AuditEvent).filter_by(**scope).where(
        AuditEvent.event_type.in_(("UPSTREAM_RESULT", "CIRCUIT_PROBE")),
        AuditEvent.detail["api_id"].as_string() == str(api_id),
        AuditEvent.created_at >= datetime.now(timezone.utc) - timedelta(days=1)
    ).order_by(AuditEvent.created_at.desc()).limit(config.circuit_failures + 1))).all()
    failures = 0
    for row in rows:
        if row.event_type == "CIRCUIT_PROBE":
            continue
        if not row.detail["unhealthy"]:
            break
        failures += 1
    return rows, failures


async def smooth_boundary(db, scope, api_id):
    """Wait outside the quota lock. Only admission under lock can grant a slot."""
    end = time.monotonic() + min(12.0, remaining(db))
    while time.monotonic() < end:
        now = datetime.now(timezone.utc)
        used, oldest = (await db.execute(select(func.count(), func.min(AuditEvent.created_at)).select_from(AuditEvent).filter_by(
            **scope, event_type="CANDIDATE_SELECTED").where(
            AuditEvent.detail["api_id"].as_string() == str(api_id),
            AuditEvent.created_at >= now - timedelta(minutes=1)))).one()
        pause = 0.0
        if used >= get_settings().api_retries_per_minute:
            pause = 60 - (now - oldest.replace(tzinfo=timezone.utc)).total_seconds()
        # A monotonic backoff may end before the wall-clock Retry-After expires.
        rows, _ = await history(db, scope, api_id)
        if rows and rows[0].event_type == "UPSTREAM_RESULT":
            last = rows[0]
            age = (now - last.created_at.replace(tzinfo=timezone.utc)).total_seconds()
            delay = last.detail.get("retry_after", 0)
            if delay > 0:
                pause = max(pause, delay - age)
        if pause <= 0 or pause + .01 >= end - time.monotonic():
            return
        await asyncio.sleep(pause + .01)


async def admission(db, scope, api_id, corr, *, retry=False):
    """Called inside the existing dispatch quota transaction lock, before committing a reservation."""
    cfg = get_settings()
    rows, failures = await history(db, scope, api_id)
    now = datetime.now(timezone.utc)
    probe = False
    if rows:
        last = rows[0]
        age = (now - last.created_at.replace(tzinfo=timezone.utc)).total_seconds()
        # A backwards wall-clock step cannot create a Retry-After where none
        # was requested. Positive delays and circuit holds stay conservative.
        delay = last.detail.get("retry_after", 0)
        wait = delay - age if delay > 0 else 0
        if failures >= cfg.circuit_failures or last.event_type == "CIRCUIT_PROBE":
            wait = max(wait, cfg.circuit_seconds - age)
            if last.event_type == "CIRCUIT_PROBE":
                wait = max(wait, cfg.upstream_timeout_seconds + 1 - age)
            probe = wait <= 0
        if wait > 0:
            raise HTTPException(503, "Upstream temporarily paused", headers={"Retry-After": str(int(wait)+1)})
    if retry:
        used = await db.scalar(select(func.count()).select_from(AuditEvent).filter_by(
            **scope, event_type="CANDIDATE_SELECTED").where(
            AuditEvent.detail["api_id"].as_string() == str(api_id),
            AuditEvent.created_at >= now - timedelta(minutes=1)))
        if used >= cfg.api_retries_per_minute:
            raise HTTPException(429, "API correction budget exhausted")
    if probe:
        db.add(AuditEvent(**scope, correlation_id=corr, event_type="CIRCUIT_PROBE",
                          detail={"api_id": str(api_id)}, created_at=now))


async def backoff(db, scope, api_id, minimum):
    _, failures = await history(db, scope, api_id)
    base = max(minimum, min(4, 2 ** max(0, failures-1)))
    delay = min(RECOVERY_SECONDS, base + random.uniform(0, 0.2))
    if minimum > RECOVERY_SECONDS or delay >= remaining(db):
        return False
    await asyncio.sleep(delay)
    return remaining(db) > 0
