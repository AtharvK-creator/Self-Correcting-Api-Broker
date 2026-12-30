"""Operator-only Phase 2 failure pattern lifecycle."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import require_role
from app.database import get_db
from app.auth.scope import scope_of
from app.failures.lifecycle import Conflict, merge, split
from app.models.events import FailurePattern
from app.models.users import User
from app.models.recovery import AuditEvent

router = APIRouter(prefix="/failure-patterns")


class Merge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: UUID


class Split(BaseModel):
    model_config = ConfigDict(extra="forbid")
    header_present: str


def operator(user: User = Depends(require_role("ADMIN")), db: AsyncSession = Depends(get_db)):
    return user.id, scope_of(db)


@router.get("")
async def patterns(admin=Depends(operator), db: AsyncSession = Depends(get_db),
                   limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    _, scope = admin
    rows = await db.scalars(select(FailurePattern).filter_by(**scope)
                            .order_by(FailurePattern.id).limit(limit).offset(offset))
    return [dict(id=p.id, status=p.status, api_id=p.api_id, graph_node_id=p.graph_node_id,
                 method=p.attributes.get("method"), path=p.attributes.get("path"),
                 fingerprint=p.fingerprint, failure_class=p.failure_class,
                 http_status=p.http_status, occurrence_count=p.occurrence_count,
                 split_header=p.attributes.get("split_header")) for p in rows]


async def apply(db, admin, operation, *args):
    actor_id, scope = admin
    try:
        return await db.run_sync(operation, scope, actor_id, *args)
    except LookupError as exc:
        raise HTTPException(404, "Pattern not found") from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/{source_id}/merge")
async def merge_patterns(source_id: UUID, payload: Merge, admin=Depends(operator),
                         db: AsyncSession = Depends(get_db)):
    return await apply(db, admin, merge, source_id, payload.target_id)


@router.post("/{source_id}/split")
async def split_pattern(source_id: UUID, payload: Split, admin=Depends(operator),
                        db: AsyncSession = Depends(get_db)):
    return await apply(db, admin, split, source_id, payload.header_present)


@router.get("/audit")
async def audit(admin=Depends(operator), db: AsyncSession = Depends(get_db),
                limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    _, scope = admin
    rows = await db.scalars(select(AuditEvent).filter_by(**scope)
                            .where(AuditEvent.event_type.in_(["PATTERN_MERGED", "PATTERN_SPLIT", "PATTERN_ADMIN_CREATED", "ACCOUNT_CREATED", "SCOPE_GRANTED", "SCOPE_REVOKED"]))
                            .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
                            .limit(limit).offset(offset))
    return [dict(id=e.id, actor_id=e.actor_id, event_type=e.event_type, detail=e.detail,
                 created_at=e.created_at) for e in rows]
