import asyncio
import uuid
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppError, BadRequestError, ConflictError, NotFoundError
from app.core.time import utcnow
from app.models import ActivityType, CleanupSuggestion, EventStatus, SuggestionStatus, User
from app.schemas.suggestion import SuggestionRead
from app.services import gemini_service
from app.services.event_service import get_event_or_404

Sug = CleanupSuggestion
SUGGESTIONS_SUBDIR = "suggestions"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class ImageRefusedError(AppError):
    status_code = 422
    code = "image_not_dirty"


def media_root() -> Path:
    return Path(settings.MEDIA_DIR)


def _to_read(s: CleanupSuggestion, citizen_name: str) -> SuggestionRead:
    return SuggestionRead(
        id=s.id,
        citizen_id=s.citizen_id,
        citizen_name=citizen_name,
        location=s.location,
        image_url=f"/media/{s.image_path}",
        dirty_confidence=round(s.dirty_confidence, 4),
        status=s.status,
        event_id=s.event_id,
        addressed_at=s.addressed_at,
        created_at=s.created_at,
    )


async def create_suggestion(session: AsyncSession, citizen: User, location: str, data: bytes) -> SuggestionRead:
    """Accept the photo only if Gemini finds that the place needs cleaning."""
    location = location.strip()
    if not location:
        raise BadRequestError("Location is required", code="location_required")
    if len(location) > 300:
        raise BadRequestError("Location must be at most 300 characters", code="location_too_long")
    if not data:
        raise BadRequestError("Upload an image", code="image_required")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise BadRequestError(f"The image must be at most {settings.MAX_UPLOAD_MB} MB", code="image_too_large")

    try:
        photo = await asyncio.to_thread(gemini_service.read_image, data)
    except gemini_service.InvalidImageError as exc:
        raise BadRequestError(str(exc), code="invalid_image") from exc
    await session.commit()  # give the database connection back while waiting for Gemini
    try:
        is_dirty = await gemini_service.cleaning_required(photo)
    except gemini_service.ModelUnavailableError as exc:
        raise ServiceUnavailableError(
            "Image verification is not available right now, please try again later",
            code="model_unavailable",
            details={"model_status": str(exc)},
        ) from exc

    if not is_dirty:
        raise ImageRefusedError(
            "Suggestion refused: the photo does not show an unclean place",
            details={"label": "Clean", "confidence": 1.0},  # Gemini answers YES / NO, without a score
        )

    relative = f"{SUGGESTIONS_SUBDIR}/{uuid.uuid4().hex}.{photo.extension}"
    target = media_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    suggestion = Sug(citizen_id=citizen.id, location=location, image_path=relative, dirty_confidence=1.0)
    session.add(suggestion)
    try:
        await session.commit()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    await session.refresh(suggestion)
    return _to_read(suggestion, citizen.full_name)


async def list_suggestions(
    session: AsyncSession, status: SuggestionStatus | None, q: str | None, limit: int, offset: int
) -> tuple[list[SuggestionRead], int]:
    conds = []
    if status:
        conds.append(Sug.status == status)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conds.append(or_(Sug.location.ilike(pattern), User.full_name.ilike(pattern)))
    base = select(Sug, User.full_name).join(User, User.id == Sug.citizen_id).where(*conds)
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (await session.execute(base.order_by(Sug.created_at.desc(), Sug.id).limit(limit).offset(offset))).all()
    return [_to_read(s, name) for s, name in rows], total


async def address_suggestion(
    session: AsyncSession, suggestion_id: uuid.UUID, admin: User, event_id: uuid.UUID
) -> SuggestionRead:
    """Link a suggestion to the cleanup campaign an admin organized for it."""
    suggestion = await session.scalar(select(Sug).where(Sug.id == suggestion_id).with_for_update())
    if suggestion is None:
        raise NotFoundError("Suggestion not found", code="suggestion_not_found")
    if suggestion.status == SuggestionStatus.ADDRESSED:
        raise ConflictError("This suggestion was already addressed", code="suggestion_already_addressed")

    event = await get_event_or_404(session, event_id)
    if event.activity_type != ActivityType.CLEANUP:
        raise BadRequestError("The event must be a cleanup campaign", code="event_not_cleanup")
    if event.status == EventStatus.CANCELLED:
        raise BadRequestError("The event is cancelled", code="event_cancelled")

    suggestion.status = SuggestionStatus.ADDRESSED
    suggestion.event_id = event.id
    suggestion.addressed_by = admin.id
    suggestion.addressed_at = utcnow()
    await session.commit()
    await session.refresh(suggestion)
    name = await session.scalar(select(User.full_name).where(User.id == suggestion.citizen_id))
    return _to_read(suggestion, name or "")
