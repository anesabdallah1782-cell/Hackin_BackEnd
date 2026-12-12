import uuid

from fastapi import APIRouter, File, Form, Query, UploadFile, status

from app.api.deps import AdminUser, CitizenUser, DbSession
from app.core.config import settings
from app.models import SuggestionStatus
from app.schemas.common import Page
from app.schemas.suggestion import AddressSuggestionRequest, SuggestionRead
from app.services import suggestion_service

router = APIRouter(prefix="/suggestions", tags=["suggestions"])


@router.post("", response_model=SuggestionRead, status_code=status.HTTP_201_CREATED)
async def create_suggestion(
    citizen: CitizenUser,
    session: DbSession,
    image: UploadFile = File(description="JPG or PNG photo of the place"),
    location: str = Form(max_length=300, description="Where the place is, e.g. 'Oued Smar, Algiers'"),
) -> SuggestionRead:
    """Suggest a dirty place to clean. The photo is checked by the garbage-detection model:
    accepted (201) only if it shows an unclean place, otherwise refused with 422 `image_not_dirty`."""
    data = await image.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    return await suggestion_service.create_suggestion(session, citizen, location, data)


@router.get("", response_model=Page[SuggestionRead])
async def list_suggestions(
    _: AdminUser,
    session: DbSession,
    status_: SuggestionStatus | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100, description="Search in location and citizen name"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[SuggestionRead]:
    """Citizens' suggestions, newest first (admin only)."""
    items, total = await suggestion_service.list_suggestions(session, status_, q, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/{suggestion_id}/address", response_model=SuggestionRead)
async def address_suggestion(
    suggestion_id: uuid.UUID, data: AddressSuggestionRequest, admin: AdminUser, session: DbSession
) -> SuggestionRead:
    """Mark a suggestion as addressed by the cleanup campaign `event_id` (admin only)."""
    return await suggestion_service.address_suggestion(session, suggestion_id, admin, data.event_id)
