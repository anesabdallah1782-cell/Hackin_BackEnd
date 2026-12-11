import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActivityType, EnvironmentalEvent, PointsTransaction
from app.schemas.leaderboard import PointsHistory, PointsTransactionRead

PT = PointsTransaction
Ev = EnvironmentalEvent


async def get_points_history(
    session: AsyncSession, user_id: uuid.UUID, activity_type: ActivityType | None, limit: int, offset: int
) -> PointsHistory:
    conds = [PT.user_id == user_id]
    if activity_type:
        conds.append(Ev.activity_type == activity_type)
    total, total_points = (
        await session.execute(
            select(func.count(PT.id), func.coalesce(func.sum(PT.points_delta), 0))
            .join(Ev, Ev.id == PT.event_id)
            .where(*conds)
        )
    ).one()
    rows = await session.execute(
        select(PT, Ev.title, Ev.activity_type)
        .join(Ev, Ev.id == PT.event_id)
        .where(*conds)
        .order_by(PT.created_at.desc(), PT.id)
        .limit(limit)
        .offset(offset)
    )
    items = [
        PointsTransactionRead(
            id=tx.id,
            user_id=tx.user_id,
            event_id=tx.event_id,
            event_title=title,
            activity_type=activity,
            points_delta=tx.points_delta,
            source_type=tx.source_type.value,
            verified_by=tx.verified_by,
            created_at=tx.created_at,
        )
        for tx, title, activity in rows
    ]
    return PointsHistory(items=items, total=total, total_points=int(total_points), limit=limit, offset=offset)
