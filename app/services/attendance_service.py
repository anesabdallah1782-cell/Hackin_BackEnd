import uuid

from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.core.time import current_month_start, utcnow
from app.models import (
    EventRegistration,
    EventStatus,
    PointsSourceType,
    PointsTransaction,
    RegistrationStatus,
    User,
)
from app.schemas.registration import SkippedUser, VerifyAttendanceRequest, VerifyAttendanceResult
from app.services.event_service import get_event_or_404

Reg = EventRegistration


async def verify_attendance(
    session: AsyncSession, event_id: uuid.UUID, admin: User, data: VerifyAttendanceRequest
) -> VerifyAttendanceResult:
    """Mark attendance and award points in ONE transaction.

    Safety guarantees:
    * the event row is locked, so two verifications of the same event are serialised;
    * the ledger insert uses ON CONFLICT (event_id, user_id) DO NOTHING, and user
      totals are only incremented for rows that were actually inserted, so points
      can never be awarded twice for the same event;
    * user totals are incremented with SQL expressions (total_points + n), never
      read-modify-write in Python.
    """
    event = await get_event_or_404(session, event_id, for_update=True)
    now = utcnow()
    if event.status == EventStatus.CANCELLED:
        raise ConflictError("Cannot verify attendance for a cancelled event", code="event_cancelled")
    if event.start_at > now:
        raise ConflictError("Attendance can only be verified once the event has started", code="event_not_started")

    all_ids = set(data.user_ids) | set(data.no_show_user_ids)
    registrations = {
        r.citizen_id: r
        for r in await session.scalars(
            select(Reg).where(Reg.event_id == event_id, Reg.citizen_id.in_(all_ids)).order_by(Reg.id).with_for_update()
        )
    }

    verified: list[uuid.UUID] = []
    already: list[uuid.UUID] = []
    no_shows: list[uuid.UUID] = []
    skipped: list[SkippedUser] = []

    for uid in data.user_ids:
        reg = registrations.get(uid)
        if reg is None:
            skipped.append(SkippedUser(user_id=uid, reason="not_registered"))
        elif reg.status == RegistrationStatus.CANCELLED:
            skipped.append(SkippedUser(user_id=uid, reason="registration_cancelled"))
        elif reg.status == RegistrationStatus.ATTENDED_VERIFIED:
            already.append(uid)
        else:  # registered, or correcting an earlier no_show
            reg.status = RegistrationStatus.ATTENDED_VERIFIED
            reg.verified_by = admin.id
            reg.verified_at = now
            verified.append(uid)

    for uid in data.no_show_user_ids:
        reg = registrations.get(uid)
        if reg is None:
            skipped.append(SkippedUser(user_id=uid, reason="not_registered"))
        elif reg.status == RegistrationStatus.CANCELLED:
            skipped.append(SkippedUser(user_id=uid, reason="registration_cancelled"))
        elif reg.status == RegistrationStatus.ATTENDED_VERIFIED:
            skipped.append(SkippedUser(user_id=uid, reason="already_verified_attended"))
        else:
            reg.status = RegistrationStatus.NO_SHOW
            reg.verified_by = admin.id
            reg.verified_at = now
            no_shows.append(uid)

    awarded_ids: list[uuid.UUID] = []
    if verified:
        await session.flush()
        inserted = await session.scalars(
            pg_insert(PointsTransaction)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "user_id": uid,
                        "event_id": event_id,
                        "points_delta": event.points_reward,
                        "source_type": PointsSourceType.EVENT_ATTENDANCE,
                        "verified_by": admin.id,
                        "created_at": now,
                    }
                    for uid in verified
                ]
            )
            .on_conflict_do_nothing(index_elements=["event_id", "user_id"])
            .returning(PointsTransaction.user_id)
        )
        awarded_ids = sorted(inserted.all())

    if awarded_ids and event.points_reward > 0:
        month = current_month_start(now)
        # Lock user rows in a deterministic order to avoid deadlocks with other verifications.
        await session.execute(select(User.id).where(User.id.in_(awarded_ids)).order_by(User.id).with_for_update())
        await session.execute(
            update(User)
            .where(User.id.in_(awarded_ids))
            .values(
                total_points=User.total_points + event.points_reward,
                monthly_points=case(
                    (User.monthly_points_period == month, User.monthly_points + event.points_reward),
                    else_=event.points_reward,
                ),
                monthly_points_period=month,
            )
            .execution_options(synchronize_session=False)
        )

    if event.status == EventStatus.UPCOMING:  # the clock-based sync may not have run yet
        event.status = EventStatus.ONGOING if event.end_at > now else EventStatus.COMPLETED

    await session.commit()

    return VerifyAttendanceResult(
        event_id=event_id,
        points_per_attendee=event.points_reward,
        verified=verified,
        already_verified=already,
        marked_no_show=no_shows,
        skipped=skipped,
        total_points_awarded=len(awarded_ids) * event.points_reward,
    )
