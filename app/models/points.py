import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import PointsSourceType, pg_enum


class PointsTransaction(UUIDPrimaryKeyMixin, Base):
    """Immutable points ledger. UPDATE/DELETE are blocked by a database trigger."""

    __tablename__ = "points_transactions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("environmental_events.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    points_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[PointsSourceType] = mapped_column(
        pg_enum(PointsSourceType, "points_source_type"),
        nullable=False,
        server_default=PointsSourceType.EVENT_ATTENDANCE.value,
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_points_transactions_event_user"),
        Index("ix_points_transactions_user_created", "user_id", "created_at"),
    )
