import uuid
from datetime import datetime

from sqlalchemy import DateTime, Double, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import SuggestionStatus, pg_enum


class CleanupSuggestion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A citizen's photo of a dirty place, accepted only after Gemini found that it needs cleaning."""

    __tablename__ = "cleanup_suggestions"

    citizen_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    location: Mapped[str] = mapped_column(String(300), nullable=False)
    image_path: Mapped[str] = mapped_column(String(300), nullable=False)  # relative to MEDIA_DIR
    dirty_confidence: Mapped[float] = mapped_column(Double, nullable=False)

    status: Mapped[SuggestionStatus] = mapped_column(
        pg_enum(SuggestionStatus, "suggestion_status"), nullable=False, server_default=SuggestionStatus.PENDING.value
    )
    # The cleanup campaign an admin organized for this place.
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("environmental_events.id", ondelete="SET NULL")
    )
    addressed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    addressed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_cleanup_suggestions_status_created", "status", "created_at"),)
