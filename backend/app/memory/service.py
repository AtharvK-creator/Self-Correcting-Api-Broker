"""
Recovery memory service — FEAT-033, FEAT-034, FEAT-035.

Manages the recovery case lifecycle:
- Retrieval (by signature/context)
- Creation from successful LLM corrections
- Maturity promotion (PROPOSED → VALIDATED → ESTABLISHED)

TAD §15, PRD §14.
Maturity gates:
- PROPOSED   → VALIDATED:   success_count >= 2 after LLM origin
- VALIDATED  → ESTABLISHED: success_count >= 5, failure_count/total <= 0.2
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import structlog
from sqlalchemy import select, update
from app.failures.patterns import DEFAULT_SCOPE
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.builder import FailureContext
from app.models.recovery import (
    MATURITY_ESTABLISHED,
    MATURITY_DEPRECATED,
    AuditEvent,
    MATURITY_PROPOSED,
    MATURITY_VALIDATED,
    POLICY_AUTO_ELIGIBLE,
    PROVENANCE_DETERMINISTIC,
    PROVENANCE_LLM,
    RecoveryCase,
)

logger = structlog.get_logger(__name__)

# Maturity promotion thresholds (configurable in future)
_VALIDATED_SUCCESS_THRESHOLD = 2
_ESTABLISHED_SUCCESS_THRESHOLD = 5
_ESTABLISHED_FAILURE_RATE_MAX = 0.20


class RecoveryMemoryService:
    """Manages the recovery case lifecycle and maturity promotion."""

    def __init__(self, db: AsyncSession, scope=None, pattern_id=None):
        self.scope = scope or DEFAULT_SCOPE
        self.pattern_id = pattern_id
        self.db = db

    # ── Retrieval ─────────────────────────────────────────────────────────────

    async def find_by_pattern(self, version=None):
        if not self.pattern_id:
            return []
        result = await self.db.scalars(
            select(RecoveryCase).filter_by(**self.scope, failure_pattern_id=self.pattern_id)
            .where(RecoveryCase.maturity.in_([MATURITY_VALIDATED, MATURITY_ESTABLISHED]),
                   RecoveryCase.version_id == version)
            .order_by(RecoveryCase.confidence.desc(), RecoveryCase.id).limit(5)
        )
        return result.all()

    async def find_by_signature(
        self,
        failure_signature: str,
        *,
        min_maturity: str = MATURITY_VALIDATED,
        limit: int = 5,
    ) -> list[RecoveryCase]:
        """
        Retrieve recovery cases by failure signature.

        Only returns VALIDATED or ESTABLISHED cases by default.
        PROPOSED cases are excluded from automatic recovery paths.
        """
        maturity_order = [MATURITY_ESTABLISHED, MATURITY_VALIDATED, MATURITY_PROPOSED]
        eligible_maturities = maturity_order[: maturity_order.index(min_maturity) + 1]

        result = await self.db.execute(
            select(RecoveryCase).filter_by(**self.scope, failure_pattern_id=self.pattern_id)
            .where(
                RecoveryCase.failure_signature == failure_signature,
                RecoveryCase.maturity.in_(eligible_maturities),
            )
            .order_by(RecoveryCase.confidence.desc())
            .limit(limit)
        )
        return result.scalars().all()

    async def find_by_context(
        self,
        context: FailureContext,
        *,
        min_maturity: str = MATURITY_VALIDATED,
        limit: int = 5,
    ) -> list[RecoveryCase]:
        """Retrieve recovery cases by context signature."""
        maturity_order = [MATURITY_ESTABLISHED, MATURITY_VALIDATED, MATURITY_PROPOSED]
        eligible_maturities = maturity_order[: maturity_order.index(min_maturity) + 1]

        result = await self.db.execute(
            select(RecoveryCase).filter_by(**self.scope, failure_pattern_id=self.pattern_id)
            .where(
                RecoveryCase.context_signature == context.context_signature,
                RecoveryCase.maturity.in_(eligible_maturities),
            )
            .order_by(RecoveryCase.confidence.desc())
            .limit(limit)
        )
        return result.scalars().all()

    # ── Creation ──────────────────────────────────────────────────────────────

    async def _matching_case(self, context, source, action, changes, version_id):
        # Serialize concurrent discoveries for this pattern, after upstream I/O.
        query = select(RecoveryCase).filter_by(
            **self.scope, failure_pattern_id=self.pattern_id, source=source, api_id=context.api_id, version_id=version_id)
        if self.pattern_id:
            from app.models.events import FailurePattern
            await self.db.scalar(select(FailurePattern.id).filter_by(
                **self.scope, id=self.pattern_id).with_for_update())
        else:
            query = query.filter_by(failure_signature=context.failure_signature,
                                    context_signature=context.context_signature)
        cases = await self.db.scalars(query)
        return next((case for case in cases if case.correction ==
                     {"type": action, "changes": changes}), None)

    async def create_from_llm_success(
        self,
        *,
        context: FailureContext,
        action_type: str,
        changes: list,
        model_provider: str,
        model_version: str,
        confidence: float,
        version_id: uuid.UUID | None = None,
        api_id: uuid.UUID | None = None,
        endpoint_id: uuid.UUID | None = None,
    ) -> RecoveryCase:
        """
        Create a new PROPOSED recovery case from a successful LLM correction.

        Starts at PROPOSED maturity — promoted by record_outcome.
        """
        # Check if a case with this signature+context already exists
        case = await self._matching_case(context, PROVENANCE_LLM, action_type, changes, version_id)
        if case:
            # Update existing case
            return await self.record_outcome(case.id, success=True)

        case = RecoveryCase(
            **self.scope, failure_pattern_id=self.pattern_id,
            api_id=api_id or context.api_id, version_id=version_id,
            endpoint_id=endpoint_id,
            failure_signature=context.failure_signature,
            context_signature=context.context_signature,
            correction={
                "type": action_type,
                "changes": changes,
            },
            source=PROVENANCE_LLM,
            model_provider=model_provider,
            model_version=model_version,
            maturity=MATURITY_PROPOSED,
            confidence=confidence,
            success_count=1,
            failure_count=0,
            reuse_count=0,
            last_used_at=datetime.now(timezone.utc),
        )
        self.db.add(case)
        await self.db.flush()

        logger.info(
            "recovery_case_created",
            case_id=str(case.id),
            failure_signature=context.failure_signature,
            source=PROVENANCE_LLM,
        )
        return case

    async def create_from_deterministic(
        self,
        *,
        context: FailureContext,
        action_type: str,
        changes: list,
        confidence: float,
        version_id: uuid.UUID | None = None,
        api_id: uuid.UUID | None = None,
    ) -> RecoveryCase:
        """
        Create a VALIDATED recovery case from a deterministic correction.

        Deterministic cases start at VALIDATED (not PROPOSED) because they
        have inherent structural evidence.
        """
        case = await self._matching_case(context, PROVENANCE_DETERMINISTIC, action_type, changes, version_id)
        if case:
            return await self.record_outcome(case.id, success=True)

        case = RecoveryCase(
            **self.scope, failure_pattern_id=self.pattern_id,
            api_id=api_id or context.api_id, version_id=version_id,
            failure_signature=context.failure_signature,
            context_signature=context.context_signature,
            correction={"type": action_type, "changes": changes},
            source=PROVENANCE_DETERMINISTIC,
            maturity=MATURITY_VALIDATED,
            confidence=confidence,
            success_count=1,
            failure_count=0,
            reuse_count=0,
            last_used_at=datetime.now(timezone.utc),
        )
        self.db.add(case)
        await self.db.flush()
        return case

    # ── Outcome recording and maturity promotion ──────────────────────────────

    async def record_outcome(
        self,
        case_id: uuid.UUID,
        *,
        success: bool,
    ) -> RecoveryCase:
        """
        Record a success/failure outcome and promote maturity if thresholds met.

        PROPOSED → VALIDATED  : success_count >= 2
        VALIDATED → ESTABLISHED: success_count >= 5, failure_rate <= 20%
        """
        case = await self.db.scalar(
            select(RecoveryCase).filter_by(**self.scope, failure_pattern_id=self.pattern_id, id=case_id)
            .with_for_update().execution_options(populate_existing=True)
        )
        if not case:
            raise ValueError(f"RecoveryCase {case_id} not found")

        if case.maturity == MATURITY_DEPRECATED:
            return case
        case.reuse_count += 1
        if success:
            case.success_count += 1
            # Recalculate confidence using Laplace smoothing
            total = case.success_count + case.failure_count
            case.confidence = (case.success_count + 1) / (total + 2)
        else:
            case.failure_count += 1
            total = case.success_count + case.failure_count
            case.confidence = (case.success_count + 1) / (total + 2)

        case.last_used_at = datetime.now(timezone.utc)

        # Maturity promotion
        old_maturity = case.maturity
        case.maturity = self._compute_maturity(case)

        if case.maturity != old_maturity:
            await transition(self.db, self.scope, case, old_maturity, "OUTCOME")
            logger.info(
                "recovery_case_maturity_changed",
                case_id=str(case_id),
                from_maturity=old_maturity,
                to_maturity=case.maturity,
                success_count=case.success_count,
                failure_count=case.failure_count,
            )

        await self.db.flush()
        return case

    def _compute_maturity(self, case: RecoveryCase) -> str:
        total = case.failure_count + case.success_count
        if case.maturity == MATURITY_DEPRECATED:
            return case.maturity
        if case.failure_count >= 3 and case.failure_count * 2 >= total:
            return MATURITY_DEPRECATED
        if case.maturity == MATURITY_ESTABLISHED and case.failure_count / max(total, 1) > _ESTABLISHED_FAILURE_RATE_MAX:
            return MATURITY_VALIDATED
        if case.maturity == MATURITY_PROPOSED:
            if case.success_count >= _VALIDATED_SUCCESS_THRESHOLD and case.success_count > case.failure_count:
                return MATURITY_VALIDATED
        elif case.maturity == MATURITY_VALIDATED:
            failure_rate = (
                case.failure_count / total
                if case.success_count > 0
                else 1.0
            )
            if (
                case.success_count >= _ESTABLISHED_SUCCESS_THRESHOLD
                and failure_rate <= _ESTABLISHED_FAILURE_RATE_MAX
            ):
                return MATURITY_ESTABLISHED
        return case.maturity


async def transition(db, scope, case, previous, reason):
    from app.models.graph import GraphEdge
    db.add(AuditEvent(**scope, actor_id=db.info.get("actor_id"), event_type="MEMORY_TRANSITION",
                      recovery_case_id=case.id, detail={"from": previous, "to": case.maturity, "reason": reason,
                      "successes": case.success_count, "failures": case.failure_count}))
    if case.graph_node_id:
        verification = {MATURITY_DEPRECATED: "DEPRECATED", MATURITY_ESTABLISHED: "VERIFIED"}.get(
            case.maturity, "OBSERVED")
        await db.execute(update(GraphEdge).filter_by(**scope, target_node_id=case.graph_node_id,
                         edge_type="RESOLVED_BY").values(verification_status=verification,
                                                        confidence=case.confidence))
    await db.flush()
