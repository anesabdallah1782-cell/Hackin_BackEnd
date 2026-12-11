from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def current_month_start(now: datetime | None = None) -> date:
    """First day of the current month in the platform time zone (Africa/Algiers)."""
    local = (now or utcnow()).astimezone(ZoneInfo(settings.APP_TIMEZONE))
    return local.date().replace(day=1)
