"""
Broker execute endpoint — FEAT-005 / FR-001 / FR-003.

POST /api/v1/broker/execute

Full pipeline:
1. Normalize request (FEAT-004)
2. SSRF-validate target URL
3. Execute upstream (FEAT-005)
4. On success → return immediately (NFR-001)
5. On failure → run recovery orchestrator (FEAT-036)
6. Return result with full audit trail correlation
"""

import uuid
from typing import Any, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, field_validator
from app.broker import resilience, evidence
from app.broker.dispatch import reserve
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.models.events import RequestEvent

from app.broker.contracts import ExecutionData, contract_for
from app.broker.normalization import normalize_request
from app.broker.upstream import SSRFError, UpstreamExecutionError, execute_upstream
from app.database import get_db
from app.auth.scope import scope_of
from app.models.registry import Api
from app.failures.patterns import record, resolve_scope
from app.failures.classifier import classify_failure

router = APIRouter()
logger = structlog.get_logger(__name__)


class BrokerExecuteRequest(BaseModel):
    api_id: uuid.UUID
    endpoint_path: str
    method: str = "GET"

    @field_validator("endpoint_path")
    @classmethod
    def path_only(cls, value):
        from app.registry.safe_spec import safe_path, Invalid
        try:
            safe_path(value)
        except Invalid:
            raise ValueError("Invalid path or embedded credential. Use query_params separately") from None
        from urllib.parse import unquote
        decoded = unquote(value)
        if (not value.startswith("/") or decoded.startswith("//") or "?" in value or "#" in value
                or chr(92) in decoded or any(ord(c) < 32 for c in decoded)
                or any(segment in (".", "..") for segment in decoded.split("/"))):
            raise ValueError("Use a relative endpoint path and supply query_params separately")
        return value

    @field_validator("method")
    @classmethod
    def method_allowed(cls, value):
        if value.upper() not in {"GET", "HEAD", "OPTIONS", "PUT", "PATCH", "POST", "DELETE"}:
            raise ValueError("Unsupported HTTP method")
        return value.upper()

    headers: dict[str, str] = {}
    query_params: dict[str, Any] = {}
    body: dict[str, Any] | None = None
    recovery_mode: Literal["auto", "manual", "disabled"] = "auto"  # auto | manual | disabled


class BrokerExecuteResponse(BaseModel):
    correlation_id: uuid.UUID
    status: str  # success | failure | recovered | recovery_failed
    http_status: int | None = None
    response_body: Any = None
    recovery_id: uuid.UUID | None = None
    approval_id: uuid.UUID | None = None
    attempt_count: int = 1
    llm_invoked: bool = False
    message: str | None = None
    reconciliation_required: bool = False


@router.post(
    "/broker/execute",
    response_model=BrokerExecuteResponse,
    summary="Execute a request through the broker",
)
async def broker_execute(
    payload: BrokerExecuteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Execute an upstream API request through the broker.

    On success: returns the upstream response immediately.
    On failure: routes through the recovery pipeline (max 2 upstream attempts).
    """
    try:
        correlation_id = uuid.UUID(request.state.correlation_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid correlation ID") from None

    # ── 1. Resolve API record ─────────────────────────────────────────────────
    api = await db.scalar(select(Api).filter_by(**scope_of(db), id=payload.api_id))
    if not api:
        raise HTTPException(status_code=404, detail=f"API {payload.api_id} not found in registry")
    if not api.is_active:
        raise HTTPException(status_code=409, detail=f"API {api.name} is not active")

    # ── 2. Normalize request ──────────────────────────────────────────────────
    normalized = normalize_request(
        correlation_id=correlation_id,
        api_id=payload.api_id,
        endpoint_path=payload.endpoint_path,
        method=payload.method,
        headers=payload.headers,
        query_params=payload.query_params,
        body=payload.body,
        recovery_mode=payload.recovery_mode,
    )

    scope = await resolve_scope(db, api)
    resilience.remaining(db)
    # A correlation identifies one original execution. Serialize concurrent
    # deliveries before calling upstream, not only when recording the result.
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                         {"key": int.from_bytes(uuid.uuid5(api.environment_id, str(correlation_id)).bytes[:8], "big", signed=True)})
    if await db.scalar(select(RequestEvent.id).filter_by(**scope_of(db), correlation_id=correlation_id).limit(1)):
        raise HTTPException(status_code=409, detail="Correlation ID already processed")
    wire = ExecutionData(payload.headers, payload.query_params, payload.body)
    contract = await contract_for(db, scope, normalized)
    normalized.is_idempotent = contract.idempotent
    await reserve(db, scope, correlation_id, payload, api, contract)
    full_url = f"{api.base_url.rstrip('/')}{payload.endpoint_path}"

    # ── 3. Execute upstream ───────────────────────────────────────────────────
    upstream_error: UpstreamExecutionError | None = None
    upstream_resp = None

    try:
        upstream_resp = await resilience.call(db, execute_upstream, original=True,
            url=full_url,
            method=normalized.method,
            headers=wire.headers,
            query_params=wire.query_params,
            body=wire.body,
            correlation_id=correlation_id,
            registered_host=api.registered_host,
        )
    except SSRFError as exc:
        logger.error(
            "ssrf_violation",
            registered_host=api.registered_host,
            correlation_id=str(correlation_id),
            error=type(exc).__name__,
        )
        raise HTTPException(
            status_code=403,
            detail={
                "message": "SSRF protection: request destination not allowed",
                "correlation_id": str(correlation_id),
            },
        )
    except UpstreamExecutionError as exc:
        upstream_error = exc

    # ── 4. Return on success ──────────────────────────────────────────────────
    expired = isinstance(upstream_error, resilience.DeadlineExceeded)
    unsent = expired and not upstream_error.dispatched
    if not unsent:
        db.info["retry_minimum"] = resilience.observe(db, scope, api.id, correlation_id, upstream_resp)
    outcome = contract.outcome(upstream_resp) if upstream_resp else "transport_failure"
    if unsent:
        outcome = "not_dispatched"
    if outcome in ("verified", "pending"):
        await db.run_sync(record, normalized, scope, broker_mode=payload.recovery_mode, status=upstream_resp.status_code,
                          verification=outcome, latency=upstream_resp.latency_ms)
        return BrokerExecuteResponse(
            correlation_id=correlation_id,
            message=evidence.guidance(outcome),
            reconciliation_required=outcome == "pending",
            status="accepted" if outcome == "pending" else "success",
            http_status=upstream_resp.status_code,
            response_body=upstream_resp.body,
            attempt_count=1,
        )

    # ── 5. Recovery pipeline ──────────────────────────────────────────────────
    failure = classify_failure(
        http_status=upstream_resp.status_code if upstream_resp else None,
        response_body=upstream_resp.body if upstream_resp else None, error=upstream_error,
        api_id=api.id, endpoint_path=normalized.endpoint_path, correlation_id=correlation_id)
    event = await db.run_sync(record, normalized, scope, failure, broker_mode=payload.recovery_mode,
                              verification=outcome, latency=upstream_resp.latency_ms if upstream_resp else None)
    # Release the pattern lock before optional provider calls or retry backoff.
    # get_db uses expire_on_commit=False.
    await db.commit()
    if expired:
        return BrokerExecuteResponse(
            correlation_id=correlation_id, status="failure", attempt_count=0 if unsent else 1,
            reconciliation_required=not unsent,
            message="Deadline expired before dispatch" if unsent else
                    "Request deadline expired. Outcome uncertain. Reconcile before retry.")
    # An unverified 2xx may already have committed a side effect.
    unverified = upstream_resp is not None and 200 <= upstream_resp.status_code < 300
    if payload.recovery_mode == "disabled" or unverified:
        http_status = upstream_resp.status_code if upstream_resp else None
        return BrokerExecuteResponse(
            correlation_id=correlation_id,
            status="failure",
            http_status=http_status,
            response_body=upstream_resp.body if upstream_resp else None,
            attempt_count=1,
            reconciliation_required=unverified and evidence.guidance(outcome) is not None,
            message=(evidence.guidance(outcome) or "Response verification failed: " + outcome) if unverified else "Recovery disabled by caller",
        )

    from app.recovery.orchestrator import RecoveryOrchestrator, RecoveryOutcome

    orchestrator = RecoveryOrchestrator(db)
    recovery_result = await orchestrator.run(
        request=normalized,
        observation=(failure, event), wire=wire, contract=contract,
        original_http_status=upstream_resp.status_code if upstream_resp else None,
        original_response_body=upstream_resp.body if upstream_resp else None,
        upstream_error=upstream_error,
        registered_host=api.registered_host,
        is_idempotent=normalized.is_idempotent,
    )

    if recovery_result.approval_id:
        return BrokerExecuteResponse(correlation_id=correlation_id, status="approval_required",
            approval_id=recovery_result.approval_id, recovery_id=recovery_result.recovery_attempt_id,
            http_status=recovery_result.http_status, llm_invoked=recovery_result.llm_invoked,
            message="Review the correction before resubmitting the original request.")
    if recovery_result.is_success:
        return BrokerExecuteResponse(
            correlation_id=correlation_id,
            status="recovered",
            http_status=recovery_result.http_status,
            response_body=recovery_result.response_body,
            recovery_id=recovery_result.recovery_attempt_id,
            attempt_count=recovery_result.upstream_attempt_count,
            llm_invoked=recovery_result.llm_invoked,
        )
    else:
        return BrokerExecuteResponse(
            correlation_id=correlation_id,
            status="accepted" if recovery_result.outcome == RecoveryOutcome.PENDING else "recovery_failed",
            http_status=recovery_result.http_status,
            response_body=None,
            recovery_id=recovery_result.recovery_attempt_id,
            attempt_count=recovery_result.upstream_attempt_count,
            llm_invoked=recovery_result.llm_invoked,
            message=recovery_result.rejection_reason,
            reconciliation_required=recovery_result.reconciliation_required,
        )
