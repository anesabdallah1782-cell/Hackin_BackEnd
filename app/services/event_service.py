import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.time import utcnow
from app.models import (
    ActivityType,
    EnvironmentalEvent,
    EventRegistration,
    EventStatus,
    PointsTransaction,
    RegistrationStatus,
    User,
)
from app.models.enums import SPOT_HOLDING_STATUSES
from app.schemas.event import EventCreate, EventDetail, EventRead, EventUpdate
from app.services.geo import bounding_box, haversine_km

Ev = EnvironmentalEvent
Reg = EventRegistration

DISCOVERY_STATUSES = (EventStatus.UPCOMING, EventStatus.ONGOING)
_STATUS_ORDER = {EventStatus.UPCOMING: 0, EventStatus.ONGOING: 1, EventStatus.COMPLETED: 2}
_NON_NULLABLE = {
    "title", "description", "activity_type", "wilaya", "latitude", "longitude", "start_at", "end_at",
    "max_participants", "points_reward", "provided_supplies", "required_items", "status",
}  # fmt: skip


@dataclass(slots=True)
class EventFilters:
    activity_type: ActivityType | None = None
    wilaya: str | None = None
    commune: str | None = None
    statuses: list[EventStatus] | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    q: str | None = None
    lat: float | None = None
    lng: float | None = None
    radius_km: float | None = None
    min_lat: float | None = None
    max_lat: float | None = None
    min_lng: float | None = None
    max_lng: float | None = None
    only_available: bool = False
    limit: int = 20
    offset: int = 0


def _registered_counts():
    return (
        select(Reg.event_id.label("event_id"), func.count().label("cnt"))
        .where(Reg.status.in_(SPOT_HOLDING_STATUSES))
        .group_by(Reg.event_id)
        .subquery("reg_counts")
    )


def to_event_read(event: EnvironmentalEvent, registered_count: int, distance_km: float | None = None) -> EventRead:
    spots = max(0, event.max_participants - registered_count)
    return EventRead.model_validate(event).model_copy(
        update={
            "registered_count": registered_count,
            "spots_remaining": spots,
            "is_full": spots == 0,
            "distance_km": round(distance_km, 2) if distance_km is not None else None,
        }
    )


async def count_spot_holders(session: AsyncSession, event_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(Reg).where(Reg.event_id == event_id, Reg.status.in_(SPOT_HOLDING_STATUSES))
        )
        or 0
    )


async def list_events(session: AsyncSession, f: EventFilters) -> tuple[list[EventRead], int]:
    counts = _registered_counts()
    reg_count = func.coalesce(counts.c.cnt, 0)
    conds = []

    if f.activity_type:
        conds.append(Ev.activity_type == f.activity_type)
    if f.wilaya:
        conds.append(Ev.wilaya == f.wilaya)
    if f.commune:
        conds.append(func.lower(Ev.commune) == f.commune.strip().lower())
    if f.statuses:
        conds.append(Ev.status.in_(f.statuses))
    else:  # default discovery view: open/ongoing events that have not ended
        conds += [Ev.status.in_(DISCOVERY_STATUSES), Ev.end_at > utcnow()]
    if f.date_from:
        conds.append(Ev.start_at >= f.date_from)
    if f.date_to:
        conds.append(Ev.start_at <= f.date_to)
    if f.q:
        pattern = f"%{f.q.strip()}%"
        conds.append(or_(Ev.title.ilike(pattern), Ev.description.ilike(pattern), Ev.address.ilike(pattern)))
    if f.min_lat is not None:  # map viewport
        conds += [
            Ev.latitude.between(f.min_lat, f.max_lat),
            Ev.longitude.between(f.min_lng, f.max_lng),
        ]
    if f.only_available:
        conds.append(reg_count < Ev.max_participants)

    columns: list = [Ev, reg_count.label("registered_count")]
    distance = None
    if f.lat is not None and f.lng is not None and f.radius_km is not None:
        distance = haversine_km(f.lat, f.lng, Ev.latitude, Ev.longitude)
        box = bounding_box(f.lat, f.lng, f.radius_km)
        if box:
            conds += [Ev.latitude.between(box[0], box[1]), Ev.longitude.between(box[2], box[3])]
        conds.append(distance <= f.radius_km)
        columns.append(distance.label("distance_km"))

    base: Select = select(*columns).outerjoin(counts, counts.c.event_id == Ev.id).where(*conds)
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0

    order = [distance.asc(), Ev.start_at.asc(), Ev.id] if distance is not None else [Ev.start_at.asc(), Ev.id]
    rows = (await session.execute(base.order_by(*order).limit(f.limit).offset(f.offset))).all()
    items = [
        to_event_read(row[0], row.registered_count, row.distance_km if distance is not None else None) for row in rows
    ]
    return items, total


async def get_event_or_404(
    session: AsyncSession, event_id: uuid.UUID, *, for_update: bool = False
) -> EnvironmentalEvent:
    stmt = select(Ev).where(Ev.id == event_id)
    if for_update:
        stmt = stmt.with_for_update()
    event = await session.scalar(stmt)
    if event is None:
        raise NotFoundError("Event not found", code="event_not_found")
    return event


async def get_event_detail(session: AsyncSession, event_id: uuid.UUID, user: User | None) -> EventDetail:
    event = await get_event_or_404(session, event_id)
    count = await count_spot_holders(session, event_id)
    my_status = None
    if user is not None:
        my_status = await session.scalar(select(Reg.status).where(Reg.event_id == event_id, Reg.citizen_id == user.id))
    base = to_event_read(event, count)
    return EventDetail(**base.model_dump(), my_registration_status=my_status)


async def create_event(session: AsyncSession, admin: User, data: EventCreate) -> EventRead:
    if data.start_at <= utcnow():
        raise BadRequestError("start_at must be in the future", code="start_in_past")
    event = Ev(**data.model_dump(), created_by_admin_id=admin.id, status=EventStatus.UPCOMING)
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return to_event_read(event, 0)


async def _has_awarded_points(session: AsyncSession, event_id: uuid.UUID) -> bool:
    return bool(await session.scalar(select(exists().where(PointsTransaction.event_id == event_id))))


async def update_event(session: AsyncSession, event_id: uuid.UUID, data: EventUpdate) -> EventRead:
    event = await get_event_or_404(session, event_id, for_update=True)
    if event.status in (EventStatus.CANCELLED, EventStatus.COMPLETED):
        raise ConflictError(f"A {event.status.value} event cannot be modified", code="event_locked")

    changes = data.model_dump(exclude_unset=True)
    nulls = sorted(k for k, v in changes.items() if v is None and k in _NON_NULLABLE)
    if nulls:
        raise BadRequestError(f"Fields cannot be null: {', '.join(nulls)}", code="null_field")

    start_at = changes.get("start_at", event.start_at)
    end_at = changes.get("end_at", event.end_at)
    if end_at <= start_at:
        raise BadRequestError("end_at must be after start_at", code="invalid_dates")

    registered = await count_spot_holders(session, event_id)
    if "max_participants" in changes and changes["max_participants"] < registered:
        raise ConflictError(
            f"max_participants cannot be lower than the {registered} citizens already registered",
            code="capacity_below_registrations",
        )
    if "points_reward" in changes and changes["points_reward"] != event.points_reward:
        if await _has_awarded_points(session, event_id):
            raise ConflictError("points_reward cannot change after points were awarded", code="points_already_awarded")
    if "status" in changes and _STATUS_ORDER[changes["status"]] < _STATUS_ORDER[event.status]:
        raise ConflictError(
            f"Status cannot move back from {event.status.value} to {changes['status'].value}",
            code="invalid_status_transition",
        )

    for field, value in changes.items():
        setattr(event, field, value)
    await session.commit()
    await session.refresh(event)
    return to_event_read(event, registered)


async def cancel_event(session: AsyncSession, event_id: uuid.UUID, reason: str | None) -> EventRead:
    event = await get_event_or_404(session, event_id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise ConflictError("Event is already cancelled", code="already_cancelled")
    if event.status == EventStatus.COMPLETED:
        raise ConflictError("A completed event cannot be cancelled", code="event_completed")
    if await _has_awarded_points(session, event_id):
        raise ConflictError("Attendance was already verified for this event", code="points_already_awarded")

    now = utcnow()
    event.status = EventStatus.CANCELLED
    event.cancellation_reason = reason
    event.cancelled_at = now
    await session.execute(
        update(Reg)
        .where(Reg.event_id == event_id, Reg.status == RegistrationStatus.REGISTERED)
        .values(status=RegistrationStatus.CANCELLED, cancelled_at=now)
    )
    await session.commit()
    await session.refresh(event)
    return to_event_read(event, 0)


async def sync_event_statuses(session: AsyncSession) -> tuple[int, int]:
    """Advance statuses by the clock: upcoming -> ongoing -> completed. Idempotent."""
    now = utcnow()
    started = await session.execute(
        update(Ev)
        .where(Ev.status == EventStatus.UPCOMING, Ev.start_at <= now, Ev.end_at > now)
        .values(status=EventStatus.ONGOING)
    )
    finished = await session.execute(
        update(Ev)
        .where(Ev.status.in_([EventStatus.UPCOMING, EventStatus.ONGOING]), Ev.end_at <= now)
        .values(status=EventStatus.COMPLETED)
    )
    await session.commit()
    return started.rowcount or 0, finished.rowcount or 0
