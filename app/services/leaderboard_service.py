from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import PermissionDeniedError
from app.core.time import current_month_start
from app.models import User, UserRole
from app.schemas.leaderboard import (
    LeaderboardEntry,
    LeaderboardPeriod,
    LeaderboardResponse,
    LeaderboardScope,
    MyRank,
)
from app.services.user_service import effective_monthly_points


def _score_column(period: LeaderboardPeriod):
    return User.total_points if period == LeaderboardPeriod.ALL_TIME else User.monthly_points


def _ranked_conditions(period: LeaderboardPeriod, month: date, wilaya: str | None) -> list:
    """Only active citizens with a positive score for the period are ranked.

    For the monthly board, points stored for a previous month count as 0 (lazy reset),
    so filtering on monthly_points_period keeps the ranking correct without a cron job.
    """
    conds = [User.role == UserRole.CITIZEN, User.is_active.is_(True)]
    if period == LeaderboardPeriod.ALL_TIME:
        conds.append(User.total_points > 0)
    else:
        conds += [User.monthly_points_period == month, User.monthly_points > 0]
    if wilaya:
        conds.append(User.wilaya == wilaya)
    return conds


async def get_leaderboard(
    session: AsyncSession, period: LeaderboardPeriod, wilaya: str | None, limit: int, offset: int
) -> LeaderboardResponse:
    month = current_month_start()
    score = _score_column(period)
    conds = _ranked_conditions(period, month, wilaya)

    total = await session.scalar(select(func.count()).select_from(User).where(*conds)) or 0
    rank = func.rank().over(order_by=score.desc()).label("rank")
    rows = await session.execute(
        select(User.id, User.full_name, User.wilaya, User.commune, User.avatar_url, score.label("points"), rank)
        .where(*conds)
        .order_by(score.desc(), User.full_name, User.id)
        .limit(limit)
        .offset(offset)
    )
    items = [
        LeaderboardEntry(
            rank=r.rank,
            user_id=r.id,
            full_name=r.full_name,
            wilaya=r.wilaya,
            commune=r.commune,
            avatar_url=r.avatar_url,
            points=r.points,
        )
        for r in rows
    ]
    return LeaderboardResponse(
        period=period,
        month=month if period == LeaderboardPeriod.MONTHLY else None,
        wilaya=wilaya,
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )


def _user_score(user: User, period: LeaderboardPeriod, month: date) -> int:
    return user.total_points if period == LeaderboardPeriod.ALL_TIME else effective_monthly_points(user, month)


async def get_my_rank(session: AsyncSession, user: User, period: LeaderboardPeriod, scope: LeaderboardScope) -> MyRank:
    if user.role != UserRole.CITIZEN:
        raise PermissionDeniedError("Only citizens appear on the leaderboard", code="not_ranked_role")
    month = current_month_start()
    wilaya = user.wilaya if scope == LeaderboardScope.WILAYA else None
    score = _score_column(period)
    conds = _ranked_conditions(period, month, wilaya)
    points = _user_score(user, period, month)

    total_ranked = await session.scalar(select(func.count()).select_from(User).where(*conds)) or 0
    is_ranked = points > 0 and user.is_active
    rank = None
    if is_ranked:
        higher = await session.scalar(select(func.count()).select_from(User).where(*conds, score > points)) or 0
        rank = higher + 1  # competition ranking: ties share a rank

    next_points = await session.scalar(select(func.min(score)).where(*conds, score > points))
    next_rank = None
    if next_points is not None:
        next_rank = (
            await session.scalar(select(func.count()).select_from(User).where(*conds, score > next_points)) or 0
        ) + 1

    return MyRank(
        period=period,
        scope=scope,
        month=month if period == LeaderboardPeriod.MONTHLY else None,
        wilaya=wilaya,
        points=points,
        rank=rank,
        is_ranked=is_ranked,
        total_ranked=total_ranked,
        next_rank=next_rank,
        next_rank_points=next_points,
        points_to_next_rank=(next_points - points) if next_points is not None else None,
    )


async def rank_of(
    session: AsyncSession, user: User, wilaya: str | None, period: LeaderboardPeriod = LeaderboardPeriod.ALL_TIME
) -> int | None:
    if user.role != UserRole.CITIZEN or not user.is_active:
        return None
    month = current_month_start()
    points = _user_score(user, period, month)
    if points <= 0:
        return None
    conds = _ranked_conditions(period, month, wilaya)
    higher = await session.scalar(select(func.count()).select_from(User).where(*conds, _score_column(period) > points))
    return (higher or 0) + 1
