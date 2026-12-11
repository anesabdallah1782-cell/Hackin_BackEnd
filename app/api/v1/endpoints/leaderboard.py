import uuid

from fastapi import APIRouter, Query

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.exceptions import BadRequestError
from app.core.wilayas import normalize_wilaya
from app.models import ActivityType
from app.schemas.leaderboard import LeaderboardPeriod, LeaderboardResponse, LeaderboardScope, MyRank, PointsHistory
from app.services import leaderboard_service, points_service

router = APIRouter(tags=["leaderboard"])


@router.get("/leaderboard", response_model=LeaderboardResponse)
async def leaderboard(
    session: DbSession,
    period: LeaderboardPeriod = LeaderboardPeriod.ALL_TIME,
    wilaya: str | None = Query(None, description="Omit for the national leaderboard"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> LeaderboardResponse:
    try:
        wilaya_norm = normalize_wilaya(wilaya) if wilaya else None
    except ValueError as exc:
        raise BadRequestError(str(exc), code="unknown_wilaya") from exc
    return await leaderboard_service.get_leaderboard(session, period, wilaya_norm, limit, offset)


@router.get("/leaderboard/me", response_model=MyRank)
async def my_rank(
    user: CurrentUser,
    session: DbSession,
    period: LeaderboardPeriod = LeaderboardPeriod.ALL_TIME,
    scope: LeaderboardScope = Query(LeaderboardScope.NATIONAL, description="`wilaya` uses your own wilaya"),
) -> MyRank:
    return await leaderboard_service.get_my_rank(session, user, period, scope)


points_router = APIRouter(prefix="/points", tags=["points"])


@points_router.get("/history", response_model=PointsHistory)
async def points_history(
    user: CurrentUser,
    session: DbSession,
    activity_type: ActivityType | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PointsHistory:
    """Your verified points ledger, newest first."""
    return await points_service.get_points_history(session, user.id, activity_type, limit, offset)


@points_router.get("/history/{user_id}", response_model=PointsHistory)
async def user_points_history(
    user_id: uuid.UUID,
    _: AdminUser,
    session: DbSession,
    activity_type: ActivityType | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PointsHistory:
    """Admin audit of any user's points ledger."""
    return await points_service.get_points_history(session, user_id, activity_type, limit, offset)
