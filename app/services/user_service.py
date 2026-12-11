import uuid
from datetime import date

from sqlalchemy import and_, extract, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.core.time import current_month_start, utcnow
from app.models import (
    ActivityType,
    EnvironmentalEvent,
    EventRegistration,
    EventStatus,
    PointsTransaction,
    RegistrationStatus,
    User,
)
from app.schemas.user import (
    ActivityBreakdown,
    ContributionProfile,
    MyRegistration,
    RecentActivity,
    UserRead,
    UserUpdate,
)


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID | str) -> User | None:
    return await session.get(User, uuid.UUID(str(user_id)))


def effective_monthly_points(user: User, month: date | None = None) -> int:
    """Monthly points only count if they belong to the current month (lazy reset)."""
    month = month or current_month_start()
    return user.monthly_points if user.monthly_points_period == month else 0


def to_user_read(user: User) -> UserRead:
    return UserRead.model_validate(user).model_copy(update={"monthly_points": effective_monthly_points(user)})


async def update_profile(session: AsyncSession, user: User, data: UserUpdate) -> User:
    changes = data.model_dump(exclude_unset=True)
    if "avatar_url" in changes and changes["avatar_url"] is not None:
        changes["avatar_url"] = str(changes["avatar_url"])
    for field in ("full_name", "wilaya"):
        if field in changes and changes[field] is None:
            changes.pop(field)
    if changes.get("phone"):
        taken = await session.scalar(select(User.id).where(User.phone == changes["phone"], User.id != user.id))
        if taken:
            raise ConflictError("This phone number is already in use", code="phone_taken")
    for field, value in changes.items():
        setattr(user, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("This phone number is already in use", code="phone_taken") from exc
    await session.refresh(user)
    return user


async def list_my_registrations(
    session: AsyncSession, user: User, status: RegistrationStatus | None, limit: int, offset: int
) -> tuple[list[MyRegistration], int]:
    conds = [EventRegistration.citizen_id == user.id]
    if status:
        conds.append(EventRegistration.status == status)
    total = await session.scalar(select(func.count()).select_from(EventRegistration).where(*conds)) or 0
    rows = (
        await session.execute(
            select(EventRegistration, EnvironmentalEvent)
            .join(EnvironmentalEvent, EnvironmentalEvent.id == EventRegistration.event_id)
            .where(*conds)
            .order_by(EnvironmentalEvent.start_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    items = [
        MyRegistration(
            registration_id=reg.id,
            status=reg.status,
            registered_at=reg.registered_at,
            verified_at=reg.verified_at,
            event_id=ev.id,
            event_title=ev.title,
            activity_type=ev.activity_type,
            event_status=ev.status,
            wilaya=ev.wilaya,
            commune=ev.commune,
            start_at=ev.start_at,
            end_at=ev.end_at,
            points_reward=ev.points_reward,
        )
        for reg, ev in rows
    ]
    return items, total


async def get_contribution_profile(session: AsyncSession, user: User) -> ContributionProfile:
    from app.services.leaderboard_service import rank_of  # local import avoids a cycle

    Ev, Reg, PT = EnvironmentalEvent, EventRegistration, PointsTransaction
    attended = and_(Reg.citizen_id == user.id, Reg.status == RegistrationStatus.ATTENDED_VERIFIED)

    breakdown = {t: ActivityBreakdown() for t in ActivityType}
    hours_rows = await session.execute(
        select(Ev.activity_type, func.count(), func.coalesce(func.sum(extract("epoch", Ev.end_at - Ev.start_at)), 0))
        .join(Reg, Reg.event_id == Ev.id)
        .where(attended)
        .group_by(Ev.activity_type)
    )
    for activity_type, count, seconds in hours_rows:
        breakdown[activity_type].events_attended = count
        breakdown[activity_type].volunteer_hours = round(float(seconds) / 3600, 1)

    points_rows = await session.execute(
        select(Ev.activity_type, func.coalesce(func.sum(PT.points_delta), 0))
        .join(PT, PT.event_id == Ev.id)
        .where(PT.user_id == user.id)
        .group_by(Ev.activity_type)
    )
    for activity_type, pts in points_rows:
        breakdown[activity_type].points_earned = int(pts)

    no_shows = await session.scalar(
        select(func.count()).select_from(Reg).where(Reg.citizen_id == user.id, Reg.status == RegistrationStatus.NO_SHOW)
    )
    upcoming = await session.scalar(
        select(func.count())
        .select_from(Reg)
        .join(Ev, Ev.id == Reg.event_id)
        .where(
            Reg.citizen_id == user.id,
            Reg.status == RegistrationStatus.REGISTERED,
            Ev.status.in_([EventStatus.UPCOMING, EventStatus.ONGOING]),
            Ev.end_at > utcnow(),
        )
    )
    recent_rows = await session.execute(
        select(Ev, Reg.verified_at, PT.points_delta)
        .join(Reg, Reg.event_id == Ev.id)
        .outerjoin(PT, and_(PT.event_id == Ev.id, PT.user_id == user.id))
        .where(attended)
        .order_by(Reg.verified_at.desc().nulls_last(), Ev.start_at.desc())
        .limit(10)
    )
    recent = [
        RecentActivity(
            event_id=ev.id,
            title=ev.title,
            activity_type=ev.activity_type,
            wilaya=ev.wilaya,
            commune=ev.commune,
            start_at=ev.start_at,
            points_earned=pts or 0,
            verified_at=verified_at,
        )
        for ev, verified_at, pts in recent_rows
    ]

    national = await rank_of(session, user, wilaya=None)
    regional = await rank_of(session, user, wilaya=user.wilaya)
    return ContributionProfile(
        user_id=user.id,
        full_name=user.full_name,
        wilaya=user.wilaya,
        total_events_attended=sum(b.events_attended for b in breakdown.values()),
        total_no_shows=no_shows or 0,
        upcoming_registrations=upcoming or 0,
        total_volunteer_hours=round(sum(b.volunteer_hours for b in breakdown.values()), 1),
        breakdown=breakdown,
        total_points=user.total_points,
        monthly_points=effective_monthly_points(user),
        national_rank=national,
        wilaya_rank=regional,
        recent_activities=recent,
    )
