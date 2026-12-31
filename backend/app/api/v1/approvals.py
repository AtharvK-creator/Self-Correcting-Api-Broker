"""
Approval workflow endpoints — FEAT-030, FEAT-031.
Policy management CRUD — FEAT-032.

POST   /api/v1/approvals                 — Submit for approval
GET    /api/v1/approvals                 — List pending approvals
POST   /api/v1/approvals/{id}/approve   — Approve (REVIEWER role)
POST   /api/v1/approvals/{id}/reject    — Reject (REVIEWER role)

GET    /api/v1/policies                  — List policies
POST   /api/v1/policies                  — Create policy
PATCH  /api/v1/policies/{id}             — Update policy
DELETE /api/v1/policies/{id}             — Deactivate policy
"""

import uuid
import hmac
from app.api.v1.broker import BrokerExecuteRequest, BrokerExecuteResponse
from app.broker.contracts import ExecutionData, contract_for
from app.broker.dispatch import binding, reservation
from app.broker.normalization import normalize_request
from app.config import get_settings
from app.failures.fingerprint import digest
from app.models.registry import Api
from app.models.events import RequestEvent
from app.models.recovery import AuditEvent
from datetime import datetime, timezone, timedelta
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.recovery.policy.engine import _HARDCODED_NEVER_AUTOMATIC
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.scope import scope_of
from app.models.recovery import RecoveryAttempt
from app.models.recovery import (
    ApprovalRequest,
    CorrectionCandidate,
    Policy,
    POLICY_AUTO_ELIGIBLE,
    POLICY_APPROVAL_REQUIRED,
    POLICY_NEVER_AUTOMATIC,
)

router = APIRouter()
logger = structlog.get_logger(__name__)

# ── Schemas ───────────────────────────────────────────────────────────────────

class ApprovalSubmitRequest(BaseModel):
    candidate_id: uuid.UUID
    justification: str = Field(default="", max_length=1000)


class ApprovalActionRequest(BaseModel):
    reviewer_note: str = Field(default="", max_length=1000)


class ApprovalResponse(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    correlation_id: uuid.UUID
    status: str
    justification: str
    reviewer_id: uuid.UUID | None
    reviewer_note: str | None = Field(validation_alias="review_note")
    created_at: datetime
    resolved_at: datetime | None

    model_config = {"from_attributes": True}


class PolicyCreate(BaseModel):
    action_type: str = Field(pattern="^[a-z][a-z0-9_]{0,63}$")
    tier: str
    description: str = Field(default="", max_length=500)
    is_active: bool = True


def check_tier(action, tier):
    if tier not in {POLICY_AUTO_ELIGIBLE, POLICY_APPROVAL_REQUIRED, POLICY_NEVER_AUTOMATIC}:
        raise HTTPException(422, "Unknown policy tier")
    if action in _HARDCODED_NEVER_AUTOMATIC and tier != POLICY_NEVER_AUTOMATIC:
        raise HTTPException(422, "This action is permanently prohibited")


def policy_audit(db, policy, event, previous=None):
    db.add(AuditEvent(**scope_of(db), actor_id=db.info["actor_id"], event_type=event,
                      policy_decision=policy.tier, detail=dict(policy_id=str(policy.id),
                      action=policy.action_type, active=policy.is_active, previous=previous)))


class PolicyPatch(BaseModel):
    tier: str | None = None
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class PolicyResponse(BaseModel):
    id: uuid.UUID
    action_type: str
    tier: str
    description: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Approval Workflow ─────────────────────────────────────────────────────────

@router.post(
    "/approvals",
    response_model=ApprovalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a correction candidate for manual approval",
)
async def submit_for_approval(
    payload: ApprovalSubmitRequest,
    db: AsyncSession = Depends(get_db),
):
    candidate = await db.scalar(select(CorrectionCandidate).filter_by(**scope_of(db), id=payload.candidate_id))
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    claim = await reservation(db, scope_of(db), candidate.correlation_id)
    if (not claim or claim.actor_id != db.info["actor_id"] or candidate.was_executed or not candidate.safety_passed
            or candidate.was_rejected or candidate.policy_tier == POLICY_NEVER_AUTOMATIC):
        raise HTTPException(409, "Candidate is not eligible")
    attempt = await db.scalar(select(RecoveryAttempt).filter_by(**scope_of(db),
                              correlation_id=candidate.correlation_id).with_for_update())
    if not attempt or attempt.outcome != "AWAITING_APPROVAL":
        raise HTTPException(409, "Recovery is not awaiting approval")
    # Check if already submitted
    existing = await db.execute(
        select(ApprovalRequest).filter_by(**scope_of(db)).where(
            ApprovalRequest.correlation_id == candidate.correlation_id,
        )
    )
    if existing.first():
        raise HTTPException(status_code=409, detail="Approval already exists")

    approval = ApprovalRequest(
        application_id=attempt.application_id, environment_id=attempt.environment_id,
        correlation_id=candidate.correlation_id,
        candidate_id=payload.candidate_id,
        justification=payload.justification,
        status="PENDING",
    )
    db.add(approval)
    await db.flush()
    await db.refresh(approval)
    _record(db, approval, "APPROVAL_SUBMITTED")
    logger.info("approval_submitted", approval_id=str(approval.id), candidate_id=str(payload.candidate_id))
    return approval


@router.get(
    "/approvals",
    response_model=list[ApprovalResponse],
    summary="List approval requests",
)
async def list_approvals(
    status_filter: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    q = select(ApprovalRequest).filter_by(**scope_of(db)).order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id).offset(offset).limit(limit)
    if status_filter:
        q = q.where(ApprovalRequest.status == status_filter.upper())
        if status_filter.upper() == "PENDING":
            q = q.where(ApprovalRequest.created_at >= datetime.now(timezone.utc)
                        - timedelta(seconds=get_settings().approval_ttl_seconds))
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/approvals/{approval_id}")
async def inspect_approval(approval_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    scope = scope_of(db)
    item = await db.scalar(select(ApprovalRequest).filter_by(**scope, id=approval_id))
    if not item:
        raise HTTPException(404, "Approval not found")
    candidate = await db.scalar(select(CorrectionCandidate).filter_by(**scope, id=item.candidate_id,
                                correlation_id=item.correlation_id))
    original = await db.scalar(select(RequestEvent).filter_by(**scope, attempt_number=1,
                               correlation_id=item.correlation_id))
    claim = await reservation(db, scope, item.correlation_id)
    if candidate and candidate.provenance == "PROMOTION":
        details = candidate.source_detail
        return dict(id=item.id, status=item.status, correlation_id=item.correlation_id,
                    api_id=details["api_id"], method=details["method"], path=details["path"],
                    action=candidate.action_type, changes=candidate.changes, source="PROMOTION",
                    policy=candidate.policy_tier, requester=details["requester"], safety_passed=None,
                    expires_at=item.created_at + timedelta(seconds=get_settings().approval_ttl_seconds))
    if not candidate or not original or not claim:
        raise HTTPException(409, "No bound request available")
    return dict(id=item.id, status=item.status, correlation_id=item.correlation_id,
                api_id=original.api_id, method=original.method, path=original.url,
                action=candidate.action_type, changes=candidate.changes, source=candidate.provenance,
                policy=candidate.policy_tier, requester=claim.actor_id, safety_passed=candidate.safety_passed,
                expires_at=item.created_at + timedelta(seconds=get_settings().approval_ttl_seconds))


def _fresh(approval):
    age = (datetime.now(timezone.utc) - approval.created_at).total_seconds()
    if age > get_settings().approval_ttl_seconds:
        raise HTTPException(409, "Approval expired")


def _record(db, approval, event_type, **detail):
    db.add(AuditEvent(**scope_of(db), correlation_id=approval.correlation_id, candidate_id=approval.candidate_id,
                      actor_id=db.info["actor_id"], event_type=event_type,
                      detail={"approval_id": str(approval.id), **detail}))


def _proposal(candidate):
    return digest([str(candidate.id), candidate.action_type, candidate.changes, candidate.provenance,
                   candidate.policy_tier, str(candidate.recovery_case_id), candidate.source_detail])


async def _review(db, approval_id, payload, decision):
    scope = scope_of(db)
    approval = await db.scalar(select(ApprovalRequest).filter_by(**scope, id=approval_id).with_for_update())
    if not approval:
        raise HTTPException(404, "Approval request not found")
    if approval.status != "PENDING":
        raise HTTPException(409, "Approval already resolved")
    _fresh(approval)
    claim = await reservation(db, scope, approval.correlation_id)
    if claim and claim.actor_id == db.info["actor_id"]:
        raise HTTPException(403, "A different reviewer is required")
    candidate = await db.scalar(select(CorrectionCandidate).filter_by(**scope, id=approval.candidate_id,
                                correlation_id=approval.correlation_id).with_for_update())
    if not candidate:
        raise HTTPException(409, "Approval candidate missing")
    if candidate.provenance == "PROMOTION" and candidate.source_detail["requester"] == str(db.info["actor_id"]):
        raise HTTPException(403, "A different reviewer is required")
    if claim and decision == "APPROVED" and (not candidate.safety_passed or candidate.was_rejected
            or candidate.was_executed or candidate.policy_tier == POLICY_NEVER_AUTOMATIC):
        raise HTTPException(409, "Candidate is not eligible")
    approval.status = decision
    approval.reviewer_id = db.info["actor_id"]
    approval.review_note = payload.reviewer_note
    approval.resolved_at = datetime.now(timezone.utc)
    _record(db, approval, "APPROVAL_" + decision, binding=_proposal(candidate))
    if decision == "REJECTED":
        attempt = await db.scalar(select(RecoveryAttempt).filter_by(**scope, correlation_id=approval.correlation_id,
                                   outcome="AWAITING_APPROVAL").with_for_update())
        if attempt:
            attempt.outcome = "REJECTED"
            attempt.completed_at = approval.resolved_at
    await db.flush()
    return approval


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalResponse)
async def approve_candidate(approval_id: uuid.UUID, payload: ApprovalActionRequest, db: AsyncSession = Depends(get_db)):
    return await _review(db, approval_id, payload, "APPROVED")


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalResponse)
async def reject_candidate(approval_id: uuid.UUID, payload: ApprovalActionRequest, db: AsyncSession = Depends(get_db)):
    return await _review(db, approval_id, payload, "REJECTED")


@router.post("/approvals/{approval_id}/execute", response_model=BrokerExecuteResponse)
async def execute_approved(approval_id: uuid.UUID, payload: BrokerExecuteRequest, db: AsyncSession = Depends(get_db)):
    """The original caller resupplies the wire data after a separate reviewer approves."""
    from app.recovery.orchestrator import RecoveryOrchestrator, RecoveryOutcome
    scope = scope_of(db)
    approval = await db.scalar(select(ApprovalRequest).filter_by(**scope, id=approval_id).with_for_update())
    if not approval:
        raise HTTPException(404, "Approval request not found")
    _fresh(approval)
    corr = approval.correlation_id
    claim = await reservation(db, scope, corr)
    if not claim or approval.status != "APPROVED" or not approval.reviewer_id:
        raise HTTPException(409, "No executable approval")
    if claim.actor_id != db.info["actor_id"] or claim.actor_id == approval.reviewer_id:
        raise HTTPException(403, "Original requester required")
    attempt = await db.scalar(select(RecoveryAttempt).filter_by(**scope, correlation_id=corr).with_for_update())
    candidate = await db.scalar(select(CorrectionCandidate).filter_by(**scope, id=approval.candidate_id,
                                correlation_id=corr).with_for_update())
    if (not attempt or attempt.outcome != "AWAITING_APPROVAL" or attempt.upstream_attempt_count != 1
            or attempt.selected_candidate_id or not candidate or not candidate.safety_passed
            or candidate.was_executed or candidate.was_rejected):
        raise HTTPException(409, "Recovery is no longer eligible")
    review = await db.scalar(select(AuditEvent).filter_by(**scope, correlation_id=corr, candidate_id=candidate.id,
                             actor_id=approval.reviewer_id, event_type="APPROVAL_APPROVED"))
    if not review or review.detail.get("approval_id") != str(approval.id) or review.detail.get("binding") != _proposal(candidate):
        raise HTTPException(409, "Reviewed proposal changed")
    api = await db.scalar(select(Api).filter_by(**scope, id=payload.api_id, is_active=True))
    if not api:
        raise HTTPException(404, "Active API not found")
    request = normalize_request(correlation_id=corr, **payload.model_dump())
    contract = await contract_for(db, scope, request)
    if not hmac.compare_digest(claim.detail["binding"], binding(payload, api, contract)):
        raise HTTPException(409, "Request or active API version changed")
    approval.status = "DISPATCH_RESERVED"
    _record(db, approval, "APPROVAL_CONSUMED")
    result = await RecoveryOrchestrator(db).resume(attempt=attempt, candidate=candidate, request=request,
        wire=ExecutionData(payload.headers, payload.query_params, payload.body), contract=contract, api=api)
    approval.status = "EXECUTED" if result.is_success else ("ACCEPTED" if result.outcome == RecoveryOutcome.PENDING else "FAILED")
    await db.commit()
    return BrokerExecuteResponse(correlation_id=corr, recovery_id=attempt.id, approval_id=approval.id,
        status={"EXECUTED": "recovered", "ACCEPTED": "accepted"}.get(approval.status, "recovery_failed"),
        http_status=result.http_status, response_body=result.response_body if result.is_success else None,
        attempt_count=result.upstream_attempt_count, llm_invoked=result.llm_invoked,
        message=result.rejection_reason, reconciliation_required=result.reconciliation_required)


# ── Policy Management (FEAT-032) ──────────────────────────────────────────────

@router.get(
    "/policies",
    response_model=list[PolicyResponse],
    summary="List policies",
)
async def list_policies(
    active_only: bool = True,
    db: AsyncSession = Depends(get_db),
):
    q = select(Policy).filter_by(**scope_of(db)).order_by(Policy.action_type)
    if active_only:
        q = q.where(Policy.is_active == True)
    result = await db.execute(q)
    return result.scalars().all()


@router.post(
    "/policies",
    response_model=PolicyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a policy rule",
)
async def create_policy(
    payload: PolicyCreate,
    db: AsyncSession = Depends(get_db),
):
    check_tier(payload.action_type, payload.tier)
    if await db.scalar(select(Policy.id).filter_by(**scope_of(db), action_type=payload.action_type)):
        raise HTTPException(409, "Policy already exists. Edit or reactivate the existing rule.")

    policy = Policy(
        **scope_of(db),
        action_type=payload.action_type,
        tier=payload.tier,
        description=payload.description,
        is_active=payload.is_active,
    )
    db.add(policy)
    try:
        await db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise HTTPException(409, "Policy already exists") from None
    await db.refresh(policy)
    policy_audit(db, policy, "POLICY_CREATED")
    logger.info("policy_created", action_type=payload.action_type, tier=payload.tier)
    return policy


@router.patch(
    "/policies/{policy_id}",
    response_model=PolicyResponse,
    summary="Update a policy rule",
)
async def update_policy(
    policy_id: uuid.UUID,
    payload: PolicyPatch,
    db: AsyncSession = Depends(get_db),
):
    policy = await db.scalar(select(Policy).filter_by(**scope_of(db), id=policy_id).with_for_update())
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    previous = dict(tier=policy.tier, active=policy.is_active)
    if payload.tier is not None:
        check_tier(policy.action_type, payload.tier)
        policy.tier = payload.tier

    if payload.description is not None:
        policy.description = payload.description
    if payload.is_active is not None:
        policy.is_active = payload.is_active

    policy_audit(db, policy, "POLICY_UPDATED", previous)
    await db.flush()
    return policy


@router.delete(
    "/policies/{policy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate a policy rule",
)
async def deactivate_policy(
    policy_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    policy = await db.scalar(select(Policy).filter_by(**scope_of(db), id=policy_id).with_for_update())
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    policy.is_active = False
    policy_audit(db, policy, "POLICY_DEACTIVATED")
    await db.flush()
    logger.info("policy_deactivated", policy_id=str(policy_id))
