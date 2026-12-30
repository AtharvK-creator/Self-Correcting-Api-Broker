"""
SQLAlchemy ORM models — request and failure events, failure patterns.

Covers: request_events, failure_events, failure_patterns.
Uses sa.JSON (not JSONB) for cross-dialect compatibility;
the migration uses JSONB for PostgreSQL specifically.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy import Uuid as UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.graph import GraphNode
    from app.models.recovery import RecoveryCase


class FailurePattern(Base):
    """
    Normalized and deduplicated failure pattern.
    A failure pattern represents a reusable problem entity in the contextual graph.
    Individual failure events reference this pattern without creating new graph nodes.
    """
    __tablename__ = "failure_patterns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("environments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    api_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("apis.id", ondelete="SET NULL"), nullable=True, index=True
    )
    endpoint_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True, index=True
    )
    graph_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("graph_nodes.id", ondelete="RESTRICT"), nullable=False, unique=True, index=True
    )
    fingerprint: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    failure_class: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE", server_default="ACTIVE")
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    failure_events: Mapped[list["FailureEvent"]] = relationship(
        "FailureEvent", back_populates="failure_pattern"
    )
    recovery_cases: Mapped[list["RecoveryCase"]] = relationship(
        "RecoveryCase", back_populates="failure_pattern"
    )
    graph_node: Mapped["GraphNode | None"] = relationship("GraphNode", foreign_keys=[graph_node_id])

    __table_args__ = (
        UniqueConstraint("application_id", "environment_id", "fingerprint", name="uq_failure_patterns_app_env_fingerprint"),
    )

    def __repr__(self) -> str:
        return f"<FailurePattern class={self.failure_class!r} fp={self.fingerprint!r} count={self.occurrence_count}>"


class RequestEvent(Base):
    """Records every upstream execution attempt (original + corrected)."""
    __tablename__ = "request_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=False, index=True
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("environments.id", ondelete="SET NULL"), nullable=False, index=True
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    api_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("apis.id", ondelete="SET NULL"), nullable=True, index=True
    )
    endpoint_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    # attempt_number: 1 = original, 2 = corrected.  Max 2 per correlation in MVP.
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1", default=1)
    # Normalized request context — secrets stripped before storage
    request_context: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    upstream_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_success: Mapped[bool | None] = mapped_column(nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    failure_event: Mapped["FailureEvent | None"] = relationship(back_populates="request_event", uselist=False)

    def __repr__(self) -> str:
        return f"<RequestEvent {self.method} attempt={self.attempt_number} status={self.http_status}>"


class FailureEvent(Base):
    """Normalized failure event produced by the failure classifier."""
    __tablename__ = "failure_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=False, index=True
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("environments.id", ondelete="SET NULL"), nullable=False, index=True
    )
    request_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("request_events.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    failure_pattern_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("failure_patterns.id", ondelete="SET NULL"), nullable=True, index=True
    )
    failure_class: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # failure_signature is a stable hash of (api, endpoint, failure_class, key error indicators)
    failure_signature: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Classifier confidence (1.0 = deterministic rule matched, <1.0 = heuristic)
    classifier_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0, server_default="1.0")
    is_recoverable: Mapped[bool] = mapped_column(nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    request_event: Mapped["RequestEvent"] = relationship(back_populates="failure_event")
    failure_pattern: Mapped["FailurePattern | None"] = relationship(back_populates="failure_events")

    def __repr__(self) -> str:
        return f"<FailureEvent class={self.failure_class!r} sig={self.failure_signature!r}>"
