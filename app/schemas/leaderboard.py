import enum
import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import ActivityType


class LeaderboardPeriod(enum.StrEnum):
    ALL_TIME = "all_time"
    MONTHLY = "monthly"


class LeaderboardScope(enum.StrEnum):
    NATIONAL = "national"
    WILAYA = "wilaya"


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: uuid.UUID
    full_name: str
    wilaya: str
    commune: str | None
    avatar_url: str | None
    points: int


class LeaderboardResponse(BaseModel):
    period: LeaderboardPeriod
    month: date | None
    wilaya: str | None
    total: int
    limit: int
    offset: int
    items: list[LeaderboardEntry]


class MyRank(BaseModel):
    period: LeaderboardPeriod
    scope: LeaderboardScope
    month: date | None
    wilaya: str | None
    points: int
    rank: int | None
    is_ranked: bool
    total_ranked: int
    next_rank: int | None
    next_rank_points: int | None
    points_to_next_rank: int | None


class PointsTransactionRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    event_id: uuid.UUID
    event_title: str
    activity_type: ActivityType
    points_delta: int
    source_type: str
    verified_by: uuid.UUID | None
    created_at: datetime


class PointsHistory(BaseModel):
    items: list[PointsTransactionRead]
    total: int
    total_points: int
    limit: int
    offset: int
