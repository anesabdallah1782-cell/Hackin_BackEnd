import uuid
from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.models.enums import ActivityType, EventStatus, RegistrationStatus, UserRole
from app.schemas.auth import PHONE_PATTERN
from app.schemas.common import ORMModel, validate_wilaya


class UserRead(ORMModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    role: UserRole
    wilaya: str
    commune: str | None
    avatar_url: str | None
    total_points: int
    monthly_points: int = Field(description="Points earned in the current month (Africa/Algiers)")
    is_active: bool
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    wilaya: str | None = None
    commune: str | None = Field(default=None, max_length=100)
    avatar_url: HttpUrl | None = None

    @field_validator("wilaya")
    @classmethod
    def _wilaya(cls, v: str | None) -> str | None:
        return validate_wilaya(v)


class ActivityBreakdown(BaseModel):
    events_attended: int = 0
    points_earned: int = 0
    volunteer_hours: float = 0.0


class RecentActivity(BaseModel):
    event_id: uuid.UUID
    title: str
    activity_type: ActivityType
    wilaya: str
    commune: str | None
    start_at: datetime
    points_earned: int
    verified_at: datetime | None


class ContributionProfile(BaseModel):
    user_id: uuid.UUID
    full_name: str
    wilaya: str
    total_events_attended: int
    total_no_shows: int
    upcoming_registrations: int
    total_volunteer_hours: float
    breakdown: dict[ActivityType, ActivityBreakdown]
    total_points: int
    monthly_points: int
    national_rank: int | None
    wilaya_rank: int | None
    recent_activities: list[RecentActivity]


class MyRegistration(BaseModel):
    registration_id: uuid.UUID
    status: RegistrationStatus
    registered_at: datetime
    verified_at: datetime | None
    event_id: uuid.UUID
    event_title: str
    activity_type: ActivityType
    event_status: EventStatus
    wilaya: str
    commune: str | None
    start_at: datetime
    end_at: datetime
    points_reward: int
