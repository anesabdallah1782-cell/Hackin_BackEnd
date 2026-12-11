from pydantic import BaseModel

from app.models.enums import ActivityType


class ActivityStats(BaseModel):
    events_total: int = 0
    events_upcoming: int = 0
    events_ongoing: int = 0
    events_completed: int = 0
    events_cancelled: int = 0
    registrations_active: int = 0
    attended_verified: int = 0
    no_shows: int = 0
    attendance_rate: float | None = None
    points_awarded: int = 0


class WilayaStats(BaseModel):
    wilaya: str
    events: int
    attended_verified: int
    points_awarded: int


class AnalyticsOverview(BaseModel):
    total_citizens: int
    active_participants: int
    by_activity: dict[ActivityType, ActivityStats]
    totals: ActivityStats
    top_wilayas: list[WilayaStats]
