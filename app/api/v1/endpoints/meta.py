from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import AdminUser, DbSession
from app.core.exceptions import BadRequestError
from app.core.wilayas import WILAYAS, normalize_wilaya
from app.schemas.analytics import AnalyticsOverview
from app.services import analytics_service

router = APIRouter(tags=["meta"])


class WilayaRead(BaseModel):
    code: int
    name: str
    name_ar: str


@router.get("/meta/wilayas", response_model=list[WilayaRead])
async def list_wilayas() -> list[WilayaRead]:
    return [WilayaRead(code=c, name=n, name_ar=a) for c, n, a in WILAYAS]


@router.get("/analytics/overview", response_model=AnalyticsOverview, tags=["analytics"])
async def analytics_overview(
    _: AdminUser,
    session: DbSession,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    wilaya: str | None = Query(None),
) -> AnalyticsOverview:
    """Participation analytics per activity type and top wilayas (admin only)."""
    try:
        wilaya_norm = normalize_wilaya(wilaya) if wilaya else None
    except ValueError as exc:
        raise BadRequestError(str(exc), code="unknown_wilaya") from exc
    return await analytics_service.get_overview(session, date_from, date_to, wilaya_norm)
