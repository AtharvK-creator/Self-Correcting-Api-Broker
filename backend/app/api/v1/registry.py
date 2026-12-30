"""
API Registry endpoints — FEAT-003.

GET  /api/v1/apis
POST /api/v1/apis
GET  /api/v1/apis/{api_id}
PATCH /api/v1/apis/{api_id}
"""

import uuid
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.models.registry import ApiEndpoint, ApiVersion, ApiParameter
from app.models.recovery import AuditEvent
from pydantic import BaseModel, field_validator, model_validator
from app.registry.safe_spec import base_url as validate_destination, Invalid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.scope import scope_of
from app.models.registry import Api, ApiEndpoint, ApiParameter, ApiVersion

router = APIRouter()
logger = structlog.get_logger(__name__)


# ── Schemas ───────────────────────────────────────────────────────────────────

class ApiCreate(BaseModel):
    name: str
    description: str | None = None
    base_url: str
    registered_host: str

    @model_validator(mode="after")
    def check_destination(self):
        try:
            url, host = validate_destination(self.base_url)
        except Invalid:
            raise ValueError("Invalid upstream base URL") from None
        if host != self.registered_host.lower():
            raise ValueError("Registered host must match the upstream URL")
        self.base_url, self.registered_host = url, host
        return self

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be empty")
        return v.strip()


class ApiResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    base_url: str
    registered_host: str
    is_active: bool

    model_config = {"from_attributes": True}


class ApiPatch(BaseModel):
    description: str | None = None
    is_active: bool | None = None


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/apis", response_model=list[ApiResponse], summary="List registered APIs")
async def list_apis(db: AsyncSession = Depends(get_db), include_inactive: bool = False):
    query = select(Api).filter_by(**scope_of(db)).order_by(Api.name)
    result = await db.execute(query if include_inactive else query.where(Api.is_active.is_(True)))
    return result.scalars().all()


@router.post("/apis", response_model=ApiResponse, status_code=status.HTTP_201_CREATED, summary="Register a new API")
async def create_api(payload: ApiCreate, db: AsyncSession = Depends(get_db)):
    # Check for duplicate name
    existing = await db.execute(select(Api).filter_by(**scope_of(db)).where(Api.name == payload.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"API with name '{payload.name}' already exists")

    api = Api(**scope_of(db), **payload.model_dump())
    db.add(api)
    await db.flush()
    await db.refresh(api)
    db.add(AuditEvent(**scope_of(db), actor_id=db.info["actor_id"], event_type="API_REGISTERED",
                      detail={"api_id": str(api.id)}))
    logger.info("api_registered", api_id=str(api.id), name=api.name)
    return api


@router.get("/apis/{api_id}", response_model=ApiResponse, summary="Get API by ID")
async def get_api(api_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    api = await db.scalar(select(Api).filter_by(**scope_of(db), id=api_id))
    if not api:
        raise HTTPException(status_code=404, detail="API not found")
    return api


@router.patch("/apis/{api_id}", response_model=ApiResponse, summary="Update API")
async def patch_api(api_id: uuid.UUID, payload: ApiPatch, db: AsyncSession = Depends(get_db)):
    api = await db.scalar(select(Api).filter_by(**scope_of(db), id=api_id))
    if not api:
        raise HTTPException(status_code=404, detail="API not found")
    db.add(AuditEvent(**scope_of(db), actor_id=db.info["actor_id"], event_type="API_UPDATED",
                      detail={"api_id": str(api.id), "active": payload.is_active, "fields": sorted(payload.model_fields_set)}))
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(api, field, value)
    await db.flush()
    await db.refresh(api)
    return api


@router.get("/apis/{api_id}/endpoints")
async def endpoints(api_id: uuid.UUID, offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    await get_api(api_id, db)
    rows = list(await db.scalars(select(ApiEndpoint).filter_by(api_id=api_id)
                .order_by(ApiEndpoint.path, ApiEndpoint.method, ApiEndpoint.id).offset(offset).limit(51)))
    items = {ep.id: dict(id=ep.id, path=ep.path, method=ep.method, active=ep.is_active,
                         idempotent=ep.is_idempotent, versions=[], parameters=[]) for ep in rows[:50]}
    if items:
        for ep_id, version in await db.execute(select(ApiVersion.endpoint_id, ApiVersion.version_string)
                .where(ApiVersion.endpoint_id.in_(items.keys()), ApiVersion.is_current,
                       ApiVersion.deprecated_at.is_(None)).order_by(ApiVersion.version_string)):
            items[ep_id]["versions"].append(version)
        for param in await db.scalars(select(ApiParameter).where(ApiParameter.endpoint_id.in_(items.keys()))
                                      .order_by(ApiParameter.location, ApiParameter.name)):
            items[param.endpoint_id]["parameters"].append(dict(name=param.name, location=param.location,
                type=param.data_type, required=param.is_required))
    return dict(items=list(items.values()), more=len(rows) > 50)
