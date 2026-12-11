import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.core.time import utcnow
from app.models import EnvironmentalEvent, EventRegistration, EventStatus, RegistrationStatus, User
from app.schemas.registration import AttendeeList, AttendeeRead, RegistrationRead, RegistrationResult
from app.services.event_service import count_spot_holders, get_event_or_404

Ev = EnvironmentalEvent
Reg = EventRegistration


async def register_for_event(session: AsyncSession, event_id: uuid.UUID, citizen: User) -> RegistrationResult:
    """Capacity-safe registration.

    The event row is locked (SELECT ... FOR UPDATE) for the whole transaction, so
    concurrent registrations for the same event are serialised and the capacity
    check + insert cannot interleave: max_participants is never exceeded.
    """
    event = await get_event_or_404(session, event_id, for_update=True)
    now = utcnow()
    if event.status != EventStatus.UPCOMING or event.start_at <= now:
        raise ConflictError("Registration is closed for this event", code="registration_closed")

    registration = await session.scalar(
        select(Reg).where(Reg.event_id == event_id, Reg.citizen_id == citizen.id).with_for_update()
    )
    if registration is not None and registration.status != RegistrationStatus.CANCELLED:
        raise ConflictError("You are already registered for this event", code="already_registered")

    registered = await count_spot_holders(session, event_id)
    if registered >= event.max_participants:
        raise ConflictError("This event is full", code="event_full")

    clash = (
        await session.execute(
            select(Ev.id, Ev.title)
            .join(Reg, Reg.event_id == Ev.id)
            .where(
                Reg.citizen_id == citizen.id,
                Reg.status == RegistrationStatus.REGISTERED,
                Ev.id != event_id,
                Ev.status.in_([EventStatus.UPCOMING, EventStatus.ONGOING]),
                Ev.start_at < event.end_at,
                Ev.end_at > event.start_at,
            )
            .limit(1)
        )
    ).first()
    if clash is not None:
        raise ConflictError(
            f"You are already registered for an overlapping event: {clash.title}",
            code="schedule_conflict",
            details={"event_id": str(clash.id)},
        )

    if registration is None:
        registration = Reg(
            event_id=event_id, citizen_id=citizen.id, status=RegistrationStatus.REGISTERED, registered_at=now
        )
        session.add(registration)
    else:  # re-activate a previously cancelled registration
        registration.status = RegistrationStatus.REGISTERED
        registration.registered_at = now
        registration.cancelled_at = None
    try:
        await session.commit()
    except IntegrityError as exc:  # last line of defence: uq(event_id, citizen_id)
        await session.rollback()
        raise ConflictError("You are already registered for this event", code="already_registered") from exc
    await session.refresh(registration)

    registered += 1
    return RegistrationResult(
        registration=RegistrationRead.model_validate(registration),
        registered_count=registered,
        spots_remaining=max(0, event.max_participants - registered),
    )


async def cancel_registration(session: AsyncSession, event_id: uuid.UUID, citizen: User) -> RegistrationRead:
    event = await get_event_or_404(session, event_id, for_update=True)
    registration = await session.scalar(
        select(Reg).where(Reg.event_id == event_id, Reg.citizen_id == citizen.id).with_for_update()
    )
    if registration is None or registration.status == RegistrationStatus.CANCELLED:
        raise NotFoundError("You have no active registration for this event", code="registration_not_found")
    if registration.status != RegistrationStatus.REGISTERED:
        raise ConflictError(
            "Attendance was already verified; registration can no longer be cancelled", code="already_verified"
        )
    if event.status not in (EventStatus.UPCOMING, EventStatus.ONGOING):
        raise ConflictError(f"Cannot cancel a registration for a {event.status.value} event", code="event_closed")

    registration.status = RegistrationStatus.CANCELLED
    registration.cancelled_at = utcnow()
    await session.commit()
    await session.refresh(registration)
    return RegistrationRead.model_validate(registration)


async def list_attendees(
    session: AsyncSession, event_id: uuid.UUID, status: RegistrationStatus | None = None
) -> AttendeeList:
    event = await get_event_or_404(session, event_id)
    counts = {s: 0 for s in RegistrationStatus}
    for st, n in await session.execute(
        select(Reg.status, func.count()).where(Reg.event_id == event_id).group_by(Reg.status)
    ):
        counts[st] = n

    stmt = (
        select(Reg, User)
        .join(User, User.id == Reg.citizen_id)
        .where(Reg.event_id == event_id)
        .order_by(User.full_name, Reg.registered_at)
    )
    if status:
        stmt = stmt.where(Reg.status == status)
    else:
        stmt = stmt.where(Reg.status != RegistrationStatus.CANCELLED)
    rows = (await session.execute(stmt)).all()
    items = [
        AttendeeRead(
            registration_id=reg.id,
            user_id=user.id,
            full_name=user.full_name,
            email=user.email,
            phone=user.phone,
            wilaya=user.wilaya,
            commune=user.commune,
            status=reg.status,
            registered_at=reg.registered_at,
            verified_by=reg.verified_by,
            verified_at=reg.verified_at,
        )
        for reg, user in rows
    ]
    return AttendeeList(event_id=event.id, max_participants=event.max_participants, counts=counts, items=items)
