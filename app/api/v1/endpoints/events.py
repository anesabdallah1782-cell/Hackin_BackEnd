import uuid
from datetime import datetime

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUser, CitizenUser, DbSession, OptionalUser
from app.core.exceptions import BadRequestError
from app.core.wilayas import normalize_wilaya
from app.models import ActivityType, EventStatus, RegistrationStatus
from app.schemas.common import Page
from app.schemas.event import EventCancelRequest, EventCreate, EventDetail, EventRead, EventUpdate
from app.schemas.registration import (
    AttendeeList,
    RegistrationRead,
    RegistrationResult,
    VerifyAttendanceRequest,
    VerifyAttendanceResult,
)
from app.services import attendance_service, event_service, registration_service

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=Page[EventRead])
async def list_events(
    session: DbSession,
    activity_type: ActivityType | None = None,
    wilaya: str | None = Query(None, description="Name, code (e.g. 16) or Arabic name"),
    commune: str | None = None,
    status_: list[EventStatus] | None = Query(
        None, alias="status", description="Repeatable. Default: upcoming + ongoing events that have not ended"
    ),
    date_from: datetime | None = Query(None, description="Events starting at or after"),
    date_to: datetime | None = Query(None, description="Events starting at or before"),
    q: str | None = Query(None, max_length=100, description="Text search in title/description/address"),
    lat: float | None = Query(None, ge=-90, le=90),
    lng: float | None = Query(None, ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=1000, description="Used with lat/lng; results sorted by distance"),
    min_lat: float | None = Query(None, ge=-90, le=90, description="Map viewport bounds (all four required)"),
    max_lat: float | None = Query(None, ge=-90, le=90),
    min_lng: float | None = Query(None, ge=-180, le=180),
    max_lng: float | None = Query(None, ge=-180, le=180),
    only_available: bool = Query(False, description="Only events with spots remaining"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[EventRead]:
    """Browse / map discovery. With `lat` & `lng`, filters by Haversine radius and sorts nearest first."""
    if (lat is None) != (lng is None):
        raise BadRequestError("lat and lng must be provided together", code="invalid_geo_filter")
    bounds = (min_lat, max_lat, min_lng, max_lng)
    if any(b is not None for b in bounds) and not all(b is not None for b in bounds):
        raise BadRequestError("min_lat, max_lat, min_lng and max_lng must be provided together", code="invalid_bounds")
    try:
        wilaya_norm = normalize_wilaya(wilaya) if wilaya else None
    except ValueError as exc:
        raise BadRequestError(str(exc), code="unknown_wilaya") from exc

    filters = event_service.EventFilters(
        activity_type=activity_type,
        wilaya=wilaya_norm,
        commune=commune,
        statuses=status_,
        date_from=date_from,
        date_to=date_to,
        q=q,
        lat=lat,
        lng=lng,
        radius_km=radius_km if lat is not None else None,
        min_lat=min_lat,
        max_lat=max_lat,
        min_lng=min_lng,
        max_lng=max_lng,
        only_available=only_available,
        limit=limit,
        offset=offset,
    )
    items, total = await event_service.list_events(session, filters)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=EventRead, status_code=status.HTTP_201_CREATED)
async def create_event(data: EventCreate, admin: AdminUser, session: DbSession) -> EventRead:
    return await event_service.create_event(session, admin, data)


@router.get("/{event_id}", response_model=EventDetail)
async def get_event(event_id: uuid.UUID, session: DbSession, user: OptionalUser) -> EventDetail:
    """Full details. If a valid bearer token is sent, includes `my_registration_status`."""
    return await event_service.get_event_detail(session, event_id, user)


@router.patch("/{event_id}", response_model=EventRead)
async def update_event(event_id: uuid.UUID, data: EventUpdate, _: AdminUser, session: DbSession) -> EventRead:
    return await event_service.update_event(session, event_id, data)


@router.post("/{event_id}/cancel", response_model=EventRead)
async def cancel_event(
    event_id: uuid.UUID, _: AdminUser, session: DbSession, data: EventCancelRequest | None = None
) -> EventRead:
    """Cancel an event; active registrations are cancelled too."""
    return await event_service.cancel_event(session, event_id, data.reason if data else None)


@router.post("/{event_id}/register", response_model=RegistrationResult, status_code=status.HTTP_201_CREATED)
async def register(event_id: uuid.UUID, citizen: CitizenUser, session: DbSession) -> RegistrationResult:
    return await registration_service.register_for_event(session, event_id, citizen)


@router.post("/{event_id}/cancel-registration", response_model=RegistrationRead)
async def cancel_registration(event_id: uuid.UUID, citizen: CitizenUser, session: DbSession) -> RegistrationRead:
    return await registration_service.cancel_registration(session, event_id, citizen)


@router.get("/{event_id}/attendees", response_model=AttendeeList)
async def list_attendees(
    event_id: uuid.UUID,
    _: AdminUser,
    session: DbSession,
    status_: RegistrationStatus | None = Query(None, alias="status", description="Default: all except cancelled"),
) -> AttendeeList:
    return await registration_service.list_attendees(session, event_id, status_)


@router.post("/{event_id}/verify-attendance", response_model=VerifyAttendanceResult)
async def verify_attendance(
    event_id: uuid.UUID, data: VerifyAttendanceRequest, admin: AdminUser, session: DbSession
) -> VerifyAttendanceResult:
    """Atomically mark attendees (awarding points exactly once) and no-shows."""
    return await attendance_service.verify_attendance(session, event_id, admin, data)
