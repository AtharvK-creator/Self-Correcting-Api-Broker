"""
Recovery orchestrator — FEAT-036.

Implements the full recovery pipeline per TAD §8, PRD §11, BACKEND_SPEC §6-10.

Pipeline stages:
  1. Failure classification (FEAT-006)
  2. Context building (FEAT-009)
  3. Graph construction (FEAT-010)
  4. Memory retrieval (FEAT-033)
  5. Deterministic candidate generation (FEAT-016)
  6. Confidence gate (FEAT-018) — skips LLM if sufficient
  7. LLM escalation (FEAT-020/023/024) — candidate generator only
  8. Policy classification (FEAT-025)
  9. Safety validation (FEAT-026)
  10. Candidate ranking (FEAT-019)
  11. Execution decision (FEAT-036)
  12. Memory update (FEAT-034/035)

Invariants enforced:
  - Maximum 2 upstream executions per correlation ID (TAD §14)
  - LLM never executes requests (TAD §10)
  - NEVER_AUTOMATIC candidates always rejected (SEC invariant)
  - Fail-closed on any safety validation failure
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import structlog
import asyncio
from app.broker import resilience, evidence
from app.broker.dispatch import available, dispatch_available
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy import select
from app.broker.contracts import Contract, ExecutionData, contract_for
from app.broker.transforms import proposal as contract_proposal, supported
from app.broker.normalization import NormalizedRequest, normalize_request
from app.config import get_settings
from app.models.graph import GraphEdge
from app.broker.upstream import SSRFError, UpstreamExecutionError, execute_upstream
from app.context.builder import FailureContext, build_failure_context
from app.embeddings.search import SimilaritySearchService
from app.failures.classifier import ClassifiedFailure, classify_failure
from app.graph.service import GraphService
from app.memory.service import RecoveryMemoryService
from app.memory.retrieval import neighbors, retired, operation
from app.models.events import FailureEvent
from app.models.registry import Api
from app.failures.patterns import record, resolve_scope, link_case
from app.failures.fingerprint import safe_field
from app.models.recovery import (
    AuditEvent,
    ApprovalRequest,
    CorrectionCandidate,
    ModelRun,
    POLICY_NEVER_AUTOMATIC,
    PROVENANCE_DETERMINISTIC,
    PROVENANCE_LLM,
    RecoveryAttempt,
)
from app.recovery.deterministic.confidence_gate import evaluate_confidence
from app.recovery.deterministic.templates import (
    DeterministicCandidate,
    generate_from_recovery_case,
)
from app.recovery.llm.providers import get_llm_provider
from app.recovery.llm.base import LLMInvocationResult
from app.recovery.policy.engine import PolicyEngine
from app.recovery.ranking.ranker import rank_candidates
from app.recovery.safety.validator import SafetyValidator, replay_safe

logger = structlog.get_logger(__name__)

MAX_UPSTREAM_ATTEMPTS = 2  # TAD §14: immutable invariant


def _supported_changes(action, changes, request):
    """Only persist operations the executor understands, without supplied values."""
    if action == "contract_transform":
        return supported(changes)
    if not isinstance(changes, list) or not changes:
        return False
    for change in changes:
        if not isinstance(change, dict):
            return False
        if action == "retry_after":
            delay = change.get("retry_after_seconds", 1)
            if (len(changes) != 1 or set(change) - {"action", "retry_after_seconds"}
                    or change.get("action") != "wait_and_retry"
                    or type(delay) not in (int, float) or not 0 <= delay <= 5):
                return False
            continue
        if action == "normalize_field_type":
            field = change.get("field")
            if not safe_field(field) or change != {"location": "body", "field": field} or field not in (request.body or {}):
                return False
            continue
        if action not in ("parameter_rename", "remove_optional_field"):
            return False
        if set(change) - {"action", "field", "location", "rename_to"} or change.get("action", action) != action:
            return False
        location = change.get("location", "body")
        if location not in ("body", "query"):
            return False
        fields = request.query_params if location == "query" else request.body or {}
        field = change.get("field")
        if not safe_field(field) or field not in fields:
            return False
        if action == "parameter_rename":
            target = change.get("rename_to")
            if not safe_field(target) or target in fields:
                return False
        elif "rename_to" in change:
            return False
    return True


class RecoveryOutcome:
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    TERMINAL_FAILURE = "TERMINAL_FAILURE"


class RecoveryResult:
    def __init__(
        self,
        *,
        outcome: str,
        http_status: int | None = None,
        response_body: Any = None,
        recovery_attempt_id: uuid.UUID | None = None,
        selected_candidate_id: uuid.UUID | None = None,
        upstream_attempt_count: int = 1,
        llm_invoked: bool = False,
        rejection_reason: str | None = None,
        reconciliation_required: bool = False,
        approval_id: uuid.UUID | None = None,
    ):
        self.outcome = outcome
        self.http_status = http_status
        self.response_body = response_body
        self.recovery_attempt_id = recovery_attempt_id
        self.selected_candidate_id = selected_candidate_id
        self.upstream_attempt_count = upstream_attempt_count
        self.llm_invoked = llm_invoked
        self.rejection_reason = rejection_reason
        self.reconciliation_required = reconciliation_required
        self.approval_id = approval_id

    @property
    def is_success(self) -> bool:
        return self.outcome == RecoveryOutcome.SUCCESS


class RecoveryOrchestrator:
    """
    Full recovery pipeline orchestrator.

    Thread-safety: use one instance per request (holds a DB session).
    The orchestrator owns the recovery attempt lifecycle.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    def _additional_candidates(self, failure):
        """Extension point for isolated replay. No cross-operation automation by default."""
        return ()

    async def run(
        self,
        *,
        request: NormalizedRequest,
        original_http_status: int | None,
        original_response_body: Any,
        upstream_error: UpstreamExecutionError | None,
        registered_host: str | None,
        is_idempotent: bool = False,
        observation: tuple[ClassifiedFailure, FailureEvent] | None = None,
        wire: ExecutionData | None = None,
        contract: Contract | None = None,
    ) -> RecoveryResult:
        """
        Run the full recovery pipeline for a failed request.

        Returns RecoveryResult with outcome and response data.
        """
        resilience.bound_recovery(self.db)
        correlation_id = request.correlation_id

        api = await self.db.get(Api, request.api_id)
        self.scope = await resolve_scope(self.db, api)
        self._wire = wire or ExecutionData(request.headers, request.query_params, request.body)
        self._contract = contract or await contract_for(self.db, self.scope, request)
        if observation is None:
            failure = classify_failure(
                http_status=original_http_status, response_body=original_response_body,
                error=upstream_error, api_id=request.api_id,
                endpoint_path=request.endpoint_path, correlation_id=correlation_id)
            event = await self.db.run_sync(record, request, self.scope, failure)
        else:
            failure, event = observation
        self.pattern = event.failure_pattern
        self._memory = RecoveryMemoryService(self.db, self.scope, self.pattern.id)
        self._policy = PolicyEngine(self.db, self.scope)
        self._vector_search = SimilaritySearchService(self.db, self.scope)
        self._graph = GraphService(self.db, self.scope)
        if self.db.info.get("actor_id"):
            if not await available(self.db, self.scope, ["RECOVERY_RESERVED"], get_settings().recoveries_per_minute):
                await self._audit(event_type="RECOVERY_LIMIT_REACHED", correlation_id=correlation_id)
                return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE,
                                      rejection_reason="Recovery limit reached")
            await self._audit(event_type="RECOVERY_RESERVED", correlation_id=correlation_id)
            await self.db.commit()
        attempt = RecoveryAttempt(
            **self.scope, original_request_event_id=event.request_event_id,
            failure_event_id=event.id,
            correlation_id=correlation_id,
            upstream_attempt_count=1,  # The original request counts as attempt 1
        )
        self.db.add(attempt)
        await self.db.flush()

        try:
            result = await self._pipeline(
                request=request,
                original_http_status=original_http_status,
                failure=failure,
                event=event,
                registered_host=registered_host,
                is_idempotent=is_idempotent,
                attempt=attempt,
            )
        except Exception as exc:
            # Roll back incomplete bookkeeping after a committed dispatch reservation.
            # The remote side effect may already have happened.
            if not self.db.is_active or attempt.outcome == "DISPATCH_RESERVED":
                raise
            logger.error(
                "recovery_pipeline_error",
                correlation_id=str(correlation_id),
                error=type(exc).__name__,
            )
            attempt.outcome = RecoveryOutcome.TERMINAL_FAILURE
            attempt.completed_at = datetime.now(timezone.utc)
            await self.db.flush()
            await self._audit(
                event_type="PIPELINE_ERROR",
                correlation_id=correlation_id,
                detail={"error": type(exc).__name__},
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.TERMINAL_FAILURE,
                recovery_attempt_id=attempt.id,
                upstream_attempt_count=attempt.upstream_attempt_count,
                llm_invoked=bool(attempt.llm_invoked),
                rejection_reason="Recovery pipeline error",
            )

        attempt.outcome = result.outcome
        attempt.completed_at = None if result.approval_id else datetime.now(timezone.utc)
        attempt.llm_invoked = result.llm_invoked
        if result.selected_candidate_id:
            attempt.selected_candidate_id = result.selected_candidate_id
        await self.db.flush()

        return result

    async def _pipeline(
        self,
        *,
        request: NormalizedRequest,
        original_http_status: int | None,
        failure: ClassifiedFailure,
        event: FailureEvent,
        registered_host: str | None,
        is_idempotent: bool,
        attempt: RecoveryAttempt,
    ) -> RecoveryResult:
        correlation_id = request.correlation_id

        if not failure.is_recoverable:
            logger.info(
                "failure_not_recoverable",
                failure_class=failure.failure_class,
                correlation_id=str(correlation_id),
            )
            await self._audit(
                event_type="FAILURE_NOT_RECOVERABLE",
                correlation_id=correlation_id,
                detail={"failure_class": failure.failure_class},
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.TERMINAL_FAILURE,
                http_status=original_http_status,
                recovery_attempt_id=attempt.id,
                rejection_reason=f"Failure class {failure.failure_class} is not recoverable",
            )

        # A service declaring itself unavailable without a bounded retry window
        # gets no speculative dispatch. Gateways may still recover on safe replay.
        if original_http_status == 503 and not self.db.info.get("retry_minimum"):
            await self._audit(event_type="RETRY_DEFERRED", correlation_id=correlation_id,
                              detail={"reason": "service unavailable without retry window"})
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  http_status=503, rejection_reason="Service unavailable without retry window")
        # Transient failures may follow a committed write. Never change its payload.
        replay_only = failure.failure_class in {"TIMEOUT", "CONNECTION_FAILURE", "UPSTREAM_5XX", "RATE_LIMIT"}
        if self.db.info.get("retry_minimum", 0) > resilience.RECOVERY_SECONDS or resilience.remaining(self.db) <= 0:
            await self._audit(event_type="RETRY_DEFERRED", correlation_id=correlation_id)
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  rejection_reason="Upstream wait exceeds retry window")
        if replay_only and not replay_safe(request.method, self._contract.idempotent):
            await self._audit(event_type="TIMEOUT_REPLAY_BLOCKED" if failure.failure_class == "TIMEOUT" else "REPLAY_BLOCKED", correlation_id=correlation_id,
                              detail={"reason": "unconfirmed idempotence"})
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  reconciliation_required=True,
                                  rejection_reason="Unknown upstream outcome. Reconcile before retry.")

        # Provider input contains structure only, never upstream error values.
        original_context = build_failure_context(request, failure)
        context = original_context.model_copy(update={
            "endpoint_path": self.pattern.attributes["path"],
            "error_summary": event.error_detail,
            "context_signature": self.pattern.fingerprint,
        })
        version = uuid.UUID(self._contract.version) if self._contract.version else None
        cases = await self._memory.find_by_pattern(version)
        blocked = await retired(self.db, self.scope, self.pattern.id, version)
        if not version and not cases and not self.pattern.fingerprint.startswith("fp_v2_"):
            legacy = RecoveryMemoryService(self.db, self.scope)
            cases = [case for case in await legacy.find_by_signature(failure.failure_signature)
                     if case.version_id is None and case.api_id == request.api_id and case.context_signature ==
                     original_context.context_signature]

        await self._audit(event_type="MEMORY_HIT" if cases else "MEMORY_MISS",
                          correlation_id=correlation_id)
        det_candidates: list[DeterministicCandidate] = []
        for case in cases:
            det_candidates.append(generate_from_recovery_case(context, case))

        if replay_only:
            # Only replay the original wire data. Never use a different memory or model edit.
            det_candidates = [c for c in det_candidates if c.action_type == "retry_after"
                              and c.changes == [{"action": "wait_and_retry", "retry_after_seconds": 1}]]
            if not det_candidates:
                det_candidates.append(DeterministicCandidate(
                    action_type="retry_after", changes=[{"action": "wait_and_retry", "retry_after_seconds": 1}],
                    reason="Bounded idempotent replay", confidence=.7,
                    evidence_ids=["failure_class:" + failure.failure_class]))
        elif failure.failure_class in ("SCHEMA_MISMATCH", "INVALID_PARAMETER"):
            edits = self._contract.integer_edits(self._wire)
            transforms, _ = contract_proposal(self._contract, self._wire)
            if transforms and not edits and not any(c.changes == transforms for c in det_candidates):
                det_candidates.append(DeterministicCandidate(
                    action_type="contract_transform", changes=transforms, confidence=.9,
                    reason="One lossless contract transformation validates the request",
                    evidence_ids=[self._contract.version]))
            if edits and not any(c.action_type == "normalize_field_type" and c.changes == edits
                                 for c in det_candidates):
                det_candidates.append(DeterministicCandidate(
                    action_type="normalize_field_type", changes=edits, confidence=.9,
                    reason="Declared integer fields satisfy the active contract after conversion",
                    evidence_ids=[self._contract.version]))


        # ── 7. Confidence gate ────────────────────────────────────────────────
        if failure.failure_class in ("UNKNOWN_PARAMETER", "INVALID_PARAMETER", "SCHEMA_MISMATCH"):
            rename = (self._contract.rename(self._wire) if failure.failure_class == "UNKNOWN_PARAMETER"
                      else self._contract.query_alias(self._wire))
            if rename and not any(c.changes == rename for c in det_candidates):
                det_candidates.append(DeterministicCandidate(
                    action_type="parameter_rename", changes=rename, confidence=.9,
                    reason="Unique required field matches after case normalization",
                    evidence_ids=[self._contract.version]))
        if not det_candidates and failure.failure_class in ("INVALID_PARAMETER", "SCHEMA_MISMATCH"):
            det_candidates.extend(self._additional_candidates(failure))
        suggestions = {}
        if not cases and not replay_only:
            known = blocked | {operation(c.action_type, c.changes) for c in det_candidates}

            def applicable(case):
                action = case.correction.get("type")
                changes = case.correction.get("changes")
                return (_supported_changes(action, changes, request)
                        and operation(action, changes) not in known
                        and self._contract.allows(action, changes, self._wire))

            for related, similarity in await neighbors(self.db, self.scope, self.pattern, version, self._vector_search,
                                                       applicable=applicable):
                raw = generate_from_recovery_case(context, related)
                key = operation(raw.action_type, raw.changes)
                suggestions[key] = (str(related.id), similarity)
                raw.recovery_case_id = None
                raw.reason = "Related pattern requires independent review"
                det_candidates.append(raw)
        knowledge = {case.id:case for case in cases}
        links = {}
        if cases:
            edges = await self.db.execute(select(GraphEdge.target_node_id, GraphEdge.confidence)
                .filter_by(**self.scope, source_node_id=self.pattern.graph_node_id, edge_type="RESOLVED_BY")
                .where(GraphEdge.verification_status.in_(["OBSERVED", "VERIFIED"]),
                       GraphEdge.target_node_id.in_([c.graph_node_id for c in cases if c.graph_node_id])))
            links = dict(edges.all())
        validator = SafetyValidator(registered_host=registered_host)
        persisted_candidates: list[CorrectionCandidate] = []
        original_valid = self._contract.request_valid(self._wire)

        async def consider(raw):
            action_type = getattr(raw, "action_type", "")
            provenance = getattr(raw, "source", None) or getattr(raw, "provenance", PROVENANCE_LLM)
            changes = getattr(raw, "changes", [])
            confidence = getattr(raw, "confidence", 0.5)

            if (not _supported_changes(action_type, changes, request)
                    or (action_type in ("normalize_field_type", "contract_transform")
                        and failure.failure_class not in ("SCHEMA_MISMATCH", "INVALID_PARAMETER"))):
                await self._audit(event_type="CANDIDATE_REJECTED", correlation_id=correlation_id,
                                  safety_decision="REJECT", detail={"reason": "unsupported change"})
                return
            key = operation(action_type, changes)
            if key in blocked:
                await self._audit(event_type="CANDIDATE_REJECTED", correlation_id=correlation_id,
                                  safety_decision="REJECT", detail={"reason": "retired correction"})
                return
            adjacent, similarity = suggestions.get(key, (None, 0.0))
            if not self._contract.allows(action_type, changes, self._wire):
                await self._audit(event_type="CANDIDATE_REJECTED", correlation_id=correlation_id,
                                  safety_decision="REJECT", detail={"reason": "schema mismatch"})
                return
            policy_decision = await self._policy.classify_action(action_type)
            safety_result = validator.validate(
                candidate={"type": action_type, "changes": changes},
                policy_decision=policy_decision,
                method=request.method,
                is_idempotent=is_idempotent,
                upstream_attempt_count=attempt.upstream_attempt_count,
                max_attempts=MAX_UPSTREAM_ATTEMPTS,
            )

            case = knowledge.get(getattr(raw, "recovery_case_id", None))
            wins = case.success_count if case else 0
            trials = wins + case.failure_count if case else 0
            graph = links.get(case.graph_node_id, 0.0) if case else 0.0
            props = any(self._contract.fields(loc)[0] for loc in ("body", "query"))
            signals = dict(graph_similarity=graph if case else similarity, historical_success=wins / trials if trials else 0.0,
                           schema_compatibility=float(props), failure_match=failure.classifier_confidence,
                           provenance_quality=confidence * (0.85 if provenance == PROVENANCE_LLM else 1.0))
            cand = CorrectionCandidate(
                **self.scope,
                recovery_case_id=getattr(raw, "recovery_case_id", None),
                correlation_id=correlation_id,
                action_type=action_type,
                changes=changes,
                reason="Provider suggestion" if provenance == PROVENANCE_LLM else raw.reason,
                provenance=provenance,
                source_detail=dict(signals=signals, related_case_id=adjacent, verified_successes=wins,
                                   version=self._contract.version, original_schema_valid=original_valid,
                                   model_provider=getattr(raw, "model_provider", ""),
                                   model_version=getattr(raw, "model_version", ""),
                                   evidence_ids=getattr(raw, "evidence_ids", [])),
                confidence=confidence,
                policy_tier=policy_decision.tier,
                safety_passed=safety_result.passed,
                safety_detail={"checks": safety_result.checks},
                was_rejected=not safety_result.passed,
                rejection_reason=safety_result.rejection_reason,
            )
            self.db.add(cand)
            await self.db.flush()
            persisted_candidates.append(cand)

            if safety_result.passed and (adjacent or not policy_decision.is_auto_eligible or request.recovery_mode != "auto"):
                await self._audit(event_type="APPROVAL_REQUIRED", correlation_id=correlation_id,
                                  candidate_id=cand.id, policy_decision=policy_decision.tier)
            if not safety_result.passed:
                await self._audit(
                    event_type="CANDIDATE_REJECTED",
                    correlation_id=correlation_id,
                    candidate_id=cand.id,
                    policy_decision=policy_decision.tier,
                    safety_decision="REJECT",
                    detail={"rejection_reason": safety_result.rejection_reason},
                )

        for raw in det_candidates:
            await consider(raw)

        # Count evidence per eligible correction. Do not combine unrelated cases.
        sufficient = False
        for ranked in rank_candidates([c for c in persisted_candidates
                                       if c.safety_passed and not c.source_detail.get("related_case_id") and c.policy_tier == "AUTO_ELIGIBLE"]):
            c = ranked.candidate
            signals = dict(c.source_detail["signals"])
            gate = evaluate_confidence([c], historical_success_rate=signals.pop("historical_success"),
                                       verified_successes=c.source_detail["verified_successes"],
                                       risk_penalty=ranked.risk_penalty, **signals)
            sufficient |= gate.sufficient
        attempt.deterministic_sufficient = sufficient

        # ── 8. LLM escalation (if gate insufficient) ──────────────────────────
        llm_invoked = False
        llm_candidates = []
        settings = get_settings()
        enabled = settings.llm_enabled and not (settings.app_env == "production" and settings.llm_provider == "mock")
        if (settings.llm_provider == "mock" and settings.skip_redundant_mock
                and request.recovery_mode == "auto" and not original_valid
                and any(c.provenance == PROVENANCE_DETERMINISTIC and c.safety_passed
                        and c.policy_tier == "AUTO_ELIGIBLE" and not c.source_detail.get("related_case_id")
                        for c in persisted_candidates)):
            enabled = False
        if not replay_only and not sufficient and enabled and request.recovery_mode != "disabled":
            bound = settings.llm_call_upper_bound_usd
            within_budget = (bound is not None and bound <= settings.llm_cost_budget_usd_per_request
                             if settings.app_env == "production" else settings.llm_cost_budget_usd_per_request > 0)
            enabled = within_budget and await available(
                self.db, self.scope, ["MODEL_RESERVED"], settings.model_calls_per_minute)
            if enabled and self.db.info.get("actor_id"):
                await self._audit(event_type="MODEL_RESERVED", correlation_id=correlation_id)
                await self.db.commit()
            if not enabled:
                await self._audit(event_type="MODEL_LIMIT_REACHED", correlation_id=correlation_id)
        if not replay_only and not sufficient and enabled and request.recovery_mode != "disabled":
            llm_invoked = True
            attempt.llm_invoked = True
            try:
                provider = get_llm_provider()
                graph_neighborhood = await self._get_neighborhood_summary(self.pattern.graph_node_id)
                llm_result = await asyncio.wait_for(provider.generate_candidates(
                    failure_context=context.model_dump(mode="json"),
                    api_schema=self._contract.prompt(),
                    graph_neighborhood=graph_neighborhood,
                    correlation_id=correlation_id,
                ), timeout=min(settings.llm_timeout_seconds, max(0, resilience.remaining(self.db))))
            except Exception as exc:
                logger.warning("provider_unavailable", error=type(exc).__name__)
                llm_result = LLMInvocationResult([], 0, 0, 0, False, error="unavailable")
            # Record model run
            model_run = ModelRun(
                **self.scope,
                correlation_id=correlation_id,
                provider=llm_result.model_provider,
                model=llm_result.model_version,
                prompt_tokens=llm_result.prompt_tokens,
                completion_tokens=llm_result.completion_tokens,
                latency_ms=llm_result.latency_ms,
                was_successful=llm_result.was_successful,
                error_detail="provider_error" if llm_result.error else None,
            )
            self.db.add(model_run)
            await self.db.flush()
            llm_candidates = llm_result.candidates[:3] if llm_result.was_successful else []

        for raw in llm_candidates:
            await consider(raw)

        safe_candidates = [c for c in persisted_candidates
                           if c.safety_passed and not c.source_detail.get("related_case_id") and c.policy_tier == "AUTO_ELIGIBLE"
                           and request.recovery_mode == "auto"]
        if not safe_candidates:
            reviewable = [c for c in persisted_candidates if c.safety_passed and
                          c.policy_tier in ("APPROVAL_REQUIRED", "AUTO_ELIGIBLE")]
            if reviewable and self.db.info.get("actor_id"):
                proposal = rank_candidates(reviewable)[0]
                candidate = proposal.candidate
                candidate.rank_score = proposal.rank_score
                approval = ApprovalRequest(**self.scope, correlation_id=correlation_id,
                    candidate_id=candidate.id, justification="Review requested by broker policy or manual mode")
                self.db.add(approval)
                await self.db.flush()
                await self._audit(event_type="APPROVAL_SUBMITTED", correlation_id=correlation_id,
                                  candidate_id=candidate.id, detail={"approval_id": str(approval.id)})
                return RecoveryResult(outcome="AWAITING_APPROVAL", approval_id=approval.id,
                    recovery_attempt_id=attempt.id, http_status=original_http_status, llm_invoked=llm_invoked)
            logger.warning(
                "no_safe_candidates",
                total=len(persisted_candidates),
                correlation_id=str(correlation_id),
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.TERMINAL_FAILURE,
                http_status=original_http_status,
                recovery_attempt_id=attempt.id,
                upstream_attempt_count=attempt.upstream_attempt_count,
                llm_invoked=llm_invoked,
                rejection_reason="No candidates passed safety validation",
            )

        ranked = rank_candidates(
            safe_candidates,
            failure_match=failure.classifier_confidence,
        )
        for rc in ranked:
            rc.candidate.rank_score = rc.rank_score

        return await self._execute(ranked[0].candidate, attempt, request, registered_host,
                                   cases, context, llm_invoked, llm_result if llm_invoked else None)

    async def resume(self, *, attempt, candidate, request, wire, contract, api):
        """Resume only the reviewed candidate. No proposal generation or original dispatch."""
        resilience.bound_recovery(self.db)
        from fastapi import HTTPException
        from sqlalchemy.orm import selectinload
        from types import SimpleNamespace

        self.scope = await resolve_scope(self.db, api)
        self._wire, self._contract = wire, contract
        event = await self.db.scalar(select(FailureEvent).filter_by(**self.scope, id=attempt.failure_event_id,
            correlation_id=request.correlation_id).options(selectinload(FailureEvent.failure_pattern)))
        if not event or not event.failure_pattern or event.failure_pattern.api_id != api.id or not event.is_recoverable:
            raise HTTPException(409, "Recovery evidence is unavailable")
        if event.failure_class in {"TIMEOUT", "CONNECTION_FAILURE", "UPSTREAM_5XX", "RATE_LIMIT"} and (candidate.action_type != "retry_after"
                or not replay_safe(request.method, contract.idempotent)):
            raise HTTPException(409, "Replay is no longer safe")
        self.pattern = event.failure_pattern
        self._memory = RecoveryMemoryService(self.db, self.scope, self.pattern.id)
        version = uuid.UUID(contract.version) if contract.version else None
        cases = await self._memory.find_by_pattern(version)
        adjacent = (candidate.source_detail or {}).get("related_case_id")
        if adjacent and not await neighbors(self.db, self.scope, self.pattern, version, None, source=uuid.UUID(adjacent)):
            raise HTTPException(409, "Related recovery evidence has expired")
        if candidate.recovery_case_id and not any(c.id == candidate.recovery_case_id for c in cases):
            raise HTTPException(409, "Recovery case is no longer eligible")
        decision = await PolicyEngine(self.db, self.scope).classify_action(candidate.action_type)
        if (decision.tier != candidate.policy_tier or decision.is_never_automatic
                or not (decision.requires_approval or (decision.is_auto_eligible and (adjacent or request.recovery_mode == "manual")))
                or not _supported_changes(candidate.action_type, candidate.changes, request)
                or not contract.allows(candidate.action_type, candidate.changes, wire)):
            raise HTTPException(409, "Policy or contract no longer permits this correction")
        safety = SafetyValidator(registered_host=api.registered_host).validate(
            candidate={"type": candidate.action_type, "changes": candidate.changes}, policy_decision=decision,
            method=request.method, is_idempotent=contract.idempotent,
            upstream_attempt_count=attempt.upstream_attempt_count, max_attempts=MAX_UPSTREAM_ATTEMPTS)
        if not safety.passed:
            raise HTTPException(409, "Correction failed safety validation")
        context = build_failure_context(request, event).model_copy(update={
            "endpoint_path": self.pattern.attributes["path"], "error_summary": event.error_detail,
            "context_signature": self.pattern.fingerprint})
        detail = candidate.source_detail or {}
        provider = SimpleNamespace(model_provider=detail.get("model_provider", ""),
                                   model_version=detail.get("model_version", ""))
        result = await self._execute(candidate, attempt, request, api.registered_host, cases, context,
                                     attempt.llm_invoked, provider)
        attempt.outcome = result.outcome
        attempt.completed_at = datetime.now(timezone.utc)
        return result

    async def _execute(self, best, attempt, request, registered_host, cases, context, llm_invoked, llm_result):
        correlation_id = request.correlation_id

        # ── 11. Execute corrected request ─────────────────────────────────────
        # Enforce MAX 2 upstream attempts
        if attempt.upstream_attempt_count >= MAX_UPSTREAM_ATTEMPTS:
            await self._audit(
                event_type="RETRY_BUDGET_EXHAUSTED",
                correlation_id=correlation_id,
                detail={"attempt_count": attempt.upstream_attempt_count},
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.TERMINAL_FAILURE,
                recovery_attempt_id=attempt.id,
                upstream_attempt_count=attempt.upstream_attempt_count,
                llm_invoked=llm_invoked,
                rejection_reason="Maximum upstream execution count reached",
            )

        # Build corrected request URL/params by applying the candidate
        from fastapi import HTTPException
        if best.action_type == "retry_after":
            minimum = max(best.changes[0].get("retry_after_seconds", 1), self.db.info.get("retry_minimum", 0))
            if not await resilience.backoff(self.db, self.scope, request.api_id, minimum):
                await self._audit(event_type="RETRY_DEFERRED", correlation_id=correlation_id)
                return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                      llm_invoked=llm_invoked, rejection_reason="Retry would exceed deadline")
        await resilience.smooth_boundary(self.db, self.scope, request.api_id)
        current = await self.db.scalar(select(Api).filter_by(**self.scope, id=request.api_id, is_active=True)
                                       .execution_options(populate_existing=True))
        policy = await PolicyEngine(self.db, self.scope).classify_action(best.action_type)
        contract = await contract_for(self.db, self.scope, request)
        blocked = await retired(self.db, self.scope, self.pattern.id, uuid.UUID(contract.version) if contract.version else None)
        if (operation(best.action_type, best.changes) in blocked
                or not current or current.registered_host != registered_host or policy.tier != best.policy_tier
                or contract.version != self._contract.version or contract.idempotent != self._contract.idempotent
                or not contract.allows(best.action_type, best.changes, self._wire)):
            if attempt.outcome == "AWAITING_APPROVAL":
                from fastapi import HTTPException
                raise HTTPException(409, "Execution conditions changed")
            await self._audit(event_type="CANDIDATE_REJECTED", correlation_id=correlation_id,
                              candidate_id=best.id, safety_decision="REJECT")
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  llm_invoked=llm_invoked, rejection_reason="Execution conditions changed")
        if best.action_type == "contract_transform":
            _, wire = contract_proposal(contract, self._wire)
        else:
            wire = self._wire.changed(best.action_type, best.changes)
        corrected = normalize_request(correlation_id=correlation_id, api_id=request.api_id,
            endpoint_path=request.endpoint_path, method=request.method, headers=wire.headers,
            query_params=wire.query_params, body=wire.body, recovery_mode=request.recovery_mode)

        if self.db.info.get("actor_id") and not await dispatch_available(self.db, self.scope):
            from fastapi import HTTPException
            if attempt.outcome == "AWAITING_APPROVAL":
                raise HTTPException(429, "Dispatch limit reached", headers={"Retry-After": "60"})
            await self._audit(event_type="DISPATCH_LIMIT_REACHED", correlation_id=correlation_id)
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  llm_invoked=llm_invoked, rejection_reason="Dispatch limit reached")
        try:
            if resilience.remaining(self.db) <= 0:
                raise HTTPException(503, "Dispatch deadline exhausted")
            await resilience.admission(self.db, self.scope, request.api_id, correlation_id, retry=True)
        except HTTPException as exc:
            if attempt.outcome == "AWAITING_APPROVAL":
                raise
            await self._audit(event_type="RETRY_DEFERRED", correlation_id=correlation_id, detail={"reason": exc.detail})
            return RecoveryResult(outcome=RecoveryOutcome.TERMINAL_FAILURE, recovery_attempt_id=attempt.id,
                                  llm_invoked=llm_invoked, rejection_reason=exc.detail)
        attempt.upstream_attempt_count += 1
        attempt.selected_candidate_id = best.id
        await self.db.flush()

        await self._audit(
            event_type="CANDIDATE_SELECTED",
            correlation_id=correlation_id,
            candidate_id=best.id,
            policy_decision=best.policy_tier,
            safety_decision="PASS",
            detail={"api_id": str(request.api_id), "version": contract.version,
                    "action_type": best.action_type, "rank_score": best.rank_score,
                    "recovery_id": str(attempt.id), "source": best.provenance,
                    "evidence_ids": (best.source_detail or {}).get("evidence_ids", [])},
        )

        if self.db.info.get("actor_id"):
            # Persist consumption before any corrected network I/O, including an approved retry.
            attempt.outcome = "DISPATCH_RESERVED"
            attempt.llm_invoked = llm_invoked
            await self.db.commit()
        try:
            api = await self.db.get(Api, request.api_id)
            base_url = api.base_url if api else ""
            full_url = f"{base_url.rstrip('/')}{request.endpoint_path}"

            upstream_resp = await resilience.call(self.db, execute_upstream,
                url=full_url,
                method=request.method,
                headers=wire.headers,
                query_params=wire.query_params,
                body=wire.body,
                correlation_id=correlation_id,
                registered_host=registered_host,
            )
        except (UpstreamExecutionError, SSRFError) as exc:
            logger.error(
                "corrected_request_failed",
                correlation_id=str(correlation_id),
                error=type(exc).__name__,
            )
            expired = isinstance(exc, resilience.DeadlineExceeded)
            sent = not expired or exc.dispatched
            await self._record_corrected(attempt, corrected, error=exc,
                                         verification="transport_failure" if sent else "not_dispatched")
            # An uncertain write supplies neither positive nor negative recovery evidence.
            if not expired:
                await self._record_failed_case(best, cases)
            await self._audit(event_type="RECOVERY_FAILURE", correlation_id=correlation_id,
                              candidate_id=best.id, detail={"transport_failure": sent,
                                                            "deadline_exceeded": expired, "dispatched": sent})
            best.was_executed = sent
            await self.db.flush()
            return RecoveryResult(
                outcome=RecoveryOutcome.FAILURE,
                recovery_attempt_id=attempt.id,
                selected_candidate_id=best.id,
                upstream_attempt_count=attempt.upstream_attempt_count if sent else 1,
                llm_invoked=llm_invoked,
                reconciliation_required=sent,
                rejection_reason=("Deadline expired before correction dispatch" if not sent else
                                  "Correction deadline expired. Outcome uncertain. Reconcile before retry."
                                  if expired else "Corrected request failed"),
            )

        best.was_executed = True
        await self.db.flush()

        outcome = self._contract.outcome(upstream_resp)
        await self._record_corrected(attempt, corrected, response=upstream_resp, verification=outcome)
        if outcome == "verified":
            # ── 12. Update memory on success ──────────────────────────────────
            params = dict(context=context, action_type=best.action_type, changes=best.changes,
                          confidence=best.confidence, api_id=request.api_id,
                          version_id=uuid.UUID(contract.version) if contract.version else None)
            if best.recovery_case_id:
                case = next(c for c in cases if c.id == best.recovery_case_id)
                memory = RecoveryMemoryService(self.db, self.scope, case.failure_pattern_id)
                case = await memory.record_outcome(case.id, success=True)
            elif best.provenance == PROVENANCE_LLM:
                case = await self._memory.create_from_llm_success(
                    **params, model_provider=llm_result.model_provider, model_version=llm_result.model_version)
            else:
                case = await self._memory.create_from_deterministic(**params)
            if case.maturity != "DEPRECATED":
                await self.db.run_sync(link_case, self.pattern, case)
            best.recovery_case_id = attempt.recovery_case_id = case.id
            await self.db.flush()
            await self._audit(
                event_type="RECOVERY_SUCCESS", recovery_case_id=case.id,
                correlation_id=correlation_id,
                candidate_id=best.id,
                detail={"http_status": upstream_resp.status_code},
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.SUCCESS,
                http_status=upstream_resp.status_code,
                response_body=upstream_resp.body,
                recovery_attempt_id=attempt.id,
                selected_candidate_id=best.id,
                upstream_attempt_count=attempt.upstream_attempt_count,
                llm_invoked=llm_invoked,
            )
        else:
            # Unconfirmed, invalid and pending receipts supply no learning signal.
            guidance = evidence.guidance(outcome)
            if outcome in ("business_failure", "http_failure"):
                await self._record_failed_case(best, cases)
            await self._audit(
                event_type="RECOVERY_PENDING" if outcome == "pending" else "RECOVERY_FAILURE",
                correlation_id=correlation_id,
                candidate_id=best.id,
                detail={"http_status": upstream_resp.status_code, "verification": outcome},
            )
            return RecoveryResult(
                outcome=RecoveryOutcome.PENDING if outcome == "pending" else RecoveryOutcome.FAILURE,
                http_status=upstream_resp.status_code,
                response_body=upstream_resp.body,
                recovery_attempt_id=attempt.id,
                selected_candidate_id=best.id,
                upstream_attempt_count=attempt.upstream_attempt_count,
                llm_invoked=llm_invoked,
                reconciliation_required=guidance is not None,
                rejection_reason=guidance or "Corrected request unverified: " + outcome,
            )

    async def _record_failed_case(self, best, cases):
        if best.recovery_case_id:
            case = next(c for c in cases if c.id == best.recovery_case_id)
            memory = RecoveryMemoryService(self.db, self.scope, case.failure_pattern_id)
            await memory.record_outcome(case.id, success=False)

    async def _record_corrected(self, attempt, request, response=None, error=None, verification="transport_failure"):
        if verification != "not_dispatched":
            resilience.observe(self.db, self.scope, request.api_id, request.correlation_id, response)
        status = response.status_code if response else None
        success = verification in ("verified", "pending")
        failure = None if success else classify_failure(
            http_status=status, response_body=response.body if response else None,
            error=error, api_id=request.api_id, endpoint_path=request.endpoint_path,
            correlation_id=request.correlation_id)
        async with self.db.begin_nested():
            event = await self.db.run_sync(record, request, self.scope, failure, number=2,
                                           status=status, verification=verification, latency=response.latency_ms if response else None)
        attempt.corrected_request_event_id = event.id if success else event.request_event_id

    async def _get_neighborhood_summary(
        self, context_node_id: uuid.UUID | None
    ) -> list[dict]:
        if not context_node_id:
            return []
        # 1. Try vector search (pgvector) — richer semantic results
        try:
            async with self.db.begin_nested():
                if self.db.get_bind().dialect.name == "postgresql":
                    from sqlalchemy import text
                    previous = await self.db.scalar(text("SHOW statement_timeout"))
                    await self.db.execute(text("SET LOCAL statement_timeout='500ms'"))
                similar = await self._vector_search.search_by_node_id(
                    context_node_id, node_type="FAILURE_PATTERN", limit=10, min_similarity=0.70
                )
                if self.db.get_bind().dialect.name == "postgresql":
                    await self.db.execute(text("SELECT set_config('statement_timeout', :v, true)"), {"v": previous})
            if similar:
                return [
                    {
                        "id": str(r.node_id),
                        "node_type": r.node_type,
                        "cosine_similarity": r.cosine_similarity,

                    }
                    for r in similar
                ]
        except Exception:
            pass  # pgvector not available or no embeddings yet — fall through

        # 2. Fallback: NX graph walk (always available)
        try:
            async with self.db.begin_nested():
                graph = await self._graph.neighborhood(context_node_id, max_depth=2, max_nodes=50)
            return [{"id": n["id"], "node_type": n["type"]} for n in graph["nodes"]
                    if (n["type"] != "RECOVERY_CASE" or n["attributes"].get("maturity") in ("VALIDATED", "ESTABLISHED"))
                    and (n["type"] != "FAILURE_PATTERN" or n["attributes"].get("status") == "ACTIVE")][:10]
        except Exception:
            return []

    async def _audit(
        self,
        *,
        event_type: str,
        correlation_id: uuid.UUID,
        candidate_id: uuid.UUID | None = None,
        recovery_case_id: uuid.UUID | None = None,
        policy_decision: str | None = None,
        safety_decision: str | None = None,
        detail: dict | None = None,
    ) -> None:
        event = AuditEvent(
            **self.scope,
            actor_id=self.db.info.get('actor_id'),
            event_type=event_type,
            created_at=datetime.now(timezone.utc),
            correlation_id=correlation_id,
            candidate_id=candidate_id,
            recovery_case_id=recovery_case_id,
            policy_decision=policy_decision,
            safety_decision=safety_decision,
            detail={**(detail or {}), "failure_pattern_id": str(self.pattern.id)},
        )
        self.db.add(event)
        await self.db.flush()
