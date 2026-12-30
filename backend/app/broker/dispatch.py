"""Durable dispatch reservations in the scoped, insert-only audit log."""
import hashlib
import hmac
import uuid

from fastapi import HTTPException
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.failures.fingerprint import canonical
from app.models.recovery import AuditEvent


def binding(payload, api, contract):
    # The caller supplies the original values on resume. Never store a replayable payload.
    data = [payload.model_dump(mode="json"), api.base_url, api.registered_host, contract.version]
    return hmac.digest(get_settings().secret_key.encode(), b"scap-request-v1:" + canonical(data).encode(),
                       "sha256").hex()


def reservation_id(scope, identity):
    return uuid.uuid5(scope["environment_id"], "scap-dispatch-v1:" + identity)


async def available(db, scope, events, limit):
    """Serialize the count and next reservation across all workers for one environment."""
    if not limit:
        return False
    if db.get_bind().dialect.name == "postgresql":
        key = uuid.uuid5(scope["environment_id"], events[0])
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                         {"key": int.from_bytes(key.bytes[:8], "big", signed=True)})
        cutoff = text("clock_timestamp() - interval '60 seconds'")
    else:
        from datetime import datetime, timezone, timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
    used = await db.scalar(select(func.count()).select_from(AuditEvent).filter_by(**scope).where(
        AuditEvent.event_type.in_(events), AuditEvent.created_at >= cutoff))
    return used < limit


async def dispatch_available(db, scope):
    return await available(db, scope, ["DISPATCH_RESERVED", "CANDIDATE_SELECTED", "POLL_RESERVED"],
                           get_settings().dispatches_per_minute)


async def reserve(db, scope, correlation, payload, api, contract):
    keys = [v.strip() for k, v in payload.headers.items() if k.lower() in ("idempotency-key", "x-idempotency-key")]
    if len(keys) > 1 or (keys and not 1 <= len(keys[0]) <= 255):
        raise HTTPException(422, "Supply one nonempty idempotency key of at most 255 characters")
    if not await dispatch_available(db, scope):
        raise HTTPException(429, "Environment dispatch limit reached", headers={"Retry-After": "60"})
    from app.broker.resilience import admission
    await admission(db, scope, api.id, correlation)
    fields = dict(**scope, correlation_id=correlation, actor_id=db.info.get("actor_id"))
    db.add(AuditEvent(**fields, id=reservation_id(scope, str(correlation)), event_type="DISPATCH_RESERVED",
                      detail={"binding": binding(payload, api, contract), "api_id": str(api.id), "version": contract.version}))
    if keys:
        # Deduplicate across correlation IDs even when application signing keys rotate.
        identity = str(api.id) + ":" + hashlib.sha256(keys[0].encode()).hexdigest()
        db.add(AuditEvent(**fields, id=reservation_id(scope, identity), event_type="IDEMPOTENCY_RESERVED"))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise HTTPException(409, "Dispatch already reserved. Check upstream state before reconciliation.") from None


async def reservation(db, scope, correlation):
    return await db.scalar(select(AuditEvent).filter_by(**scope, id=reservation_id(scope, str(correlation)),
                                                        correlation_id=correlation, event_type="DISPATCH_RESERVED"))
