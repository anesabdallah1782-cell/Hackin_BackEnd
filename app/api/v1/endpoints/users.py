from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.models import RegistrationStatus
from app.schemas.common import Page
from app.schemas.user import ContributionProfile, MyRegistration, UserRead, UserUpdate
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
async def read_me(user: CurrentUser) -> UserRead:
    return user_service.to_user_read(user)


@router.patch("/me", response_model=UserRead)
async def update_me(data: UserUpdate, user: CurrentUser, session: DbSession) -> UserRead:
    updated = await user_service.update_profile(session, user, data)
    return user_service.to_user_read(updated)


@router.get("/me/contributions", response_model=ContributionProfile)
async def my_contributions(user: CurrentUser, session: DbSession) -> ContributionProfile:
    """Environmental impact profile: events attended per activity, hours, points, ranks, recent activity."""
    return await user_service.get_contribution_profile(session, user)


@router.get("/me/registrations", response_model=Page[MyRegistration])
async def my_registrations(
    user: CurrentUser,
    session: DbSession,
    status: RegistrationStatus | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[MyRegistration]:
    items, total = await user_service.list_my_registrations(session, user, status, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
