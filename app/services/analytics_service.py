from datetime import datetime

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ActivityType,
    EnvironmentalEvent,
    EventRegistration,
    EventStatus,
    PointsTransaction,
    RegistrationStatus,
    User,
    UserRole,
)
from app.schemas.analytics import ActivityStats, AnalyticsOverview, WilayaStats

Ev, Reg, PT = EnvironmentalEvent, EventRegistration, PointsTransaction


def _rate(attended: int, no_shows: int) -> float | None:
    checked = attended + no_shows
    return round(attended / checked, 3) if checked else None


async def get_overview(
    session: AsyncSession, date_from: datetime | None, date_to: datetime | None, wilaya: str | None
) -> AnalyticsOverview:
    ev_conds = []
    if date_from:
        ev_conds.append(Ev.start_at >= date_from)
    if date_to:
        ev_conds.append(Ev.start_at <= date_to)
    if wilaya:
        ev_conds.append(Ev.wilaya == wilaya)

    stats = {t: ActivityStats() for t in ActivityType}

    for activity, status, n in await session.execute(
        select(Ev.activity_type, Ev.status, func.count()).where(*ev_conds).group_by(Ev.activity_type, Ev.status)
    ):
        s = stats[activity]
        s.events_total += n
        setattr(s, f"events_{status.value}", n)

    for activity, status, n in await session.execute(
        select(Ev.activity_type, Reg.status, func.count())
        .join(Ev, Ev.id == Reg.event_id)
        .where(*ev_conds)
        .group_by(Ev.activity_type, Reg.status)
    ):
        s = stats[activity]
        if status == RegistrationStatus.ATTENDED_VERIFIED:
            s.attended_verified = n
        elif status == RegistrationStatus.NO_SHOW:
            s.no_shows = n
        if status in (RegistrationStatus.REGISTERED, RegistrationStatus.ATTENDED_VERIFIED):
            s.registrations_active += n

    for activity, pts in await session.execute(
        select(Ev.activity_type, func.coalesce(func.sum(PT.points_delta), 0))
        .join(Ev, Ev.id == PT.event_id)
        .where(*ev_conds)
        .group_by(Ev.activity_type)
    ):
        stats[activity].points_awarded = int(pts)

    totals = ActivityStats()
    for s in stats.values():
        s.attendance_rate = _rate(s.attended_verified, s.no_shows)
        for field in ActivityStats.model_fields:
            if field != "attendance_rate":
                setattr(totals, field, getattr(totals, field) + getattr(s, field))
    totals.attendance_rate = _rate(totals.attended_verified, totals.no_shows)

    citizen_conds = [User.role == UserRole.CITIZEN]
    if wilaya:
        citizen_conds.append(User.wilaya == wilaya)
    total_citizens = await session.scalar(select(func.count()).select_from(User).where(*citizen_conds)) or 0
    active_participants = (
        await session.scalar(
            select(func.count(distinct(Reg.citizen_id)))
            .join(Ev, Ev.id == Reg.event_id)
            .where(Reg.status == RegistrationStatus.ATTENDED_VERIFIED, *ev_conds)
        )
        or 0
    )

    attended_sq = (
        select(Reg.event_id, func.count().label("attended"))
        .where(Reg.status == RegistrationStatus.ATTENDED_VERIFIED)
        .group_by(Reg.event_id)
        .subquery()
    )
    points_sq = select(PT.event_id, func.sum(PT.points_delta).label("pts")).group_by(PT.event_id).subquery()
    attended_sum = func.coalesce(func.sum(attended_sq.c.attended), 0)
    wilaya_rows = await session.execute(
        select(
            Ev.wilaya,
            func.count(Ev.id).label("events"),
            attended_sum.label("attended"),
            func.coalesce(func.sum(points_sq.c.pts), 0).label("pts"),
        )
        .outerjoin(attended_sq, attended_sq.c.event_id == Ev.id)
        .outerjoin(points_sq, points_sq.c.event_id == Ev.id)
        .where(Ev.status != EventStatus.CANCELLED, *ev_conds)
        .group_by(Ev.wilaya)
        .order_by(attended_sum.desc(), func.count(Ev.id).desc())
        .limit(10)
    )
    top = [
        WilayaStats(wilaya=w, events=e, attended_verified=int(a), points_awarded=int(p)) for w, e, a, p in wilaya_rows
    ]

    return AnalyticsOverview(
        total_citizens=total_citizens,
        active_participants=active_participants,
        by_activity=stats,
        totals=totals,
        top_wilayas=top,
    )
