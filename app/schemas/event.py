import uuid
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from app.models.enums import ActivityType, EventStatus, RegistrationStatus
from app.schemas.common import ORMModel, validate_wilaya

ItemList = list[str]


def _clean_items(items: list[str] | None) -> list[str] | None:
    if items is None:
        return None
    cleaned = [i.strip() for i in items if i and i.strip()]
    if any(len(i) > 200 for i in cleaned):
        raise ValueError("Each item must be at most 200 characters")
    if len(cleaned) > 50:
        raise ValueError("At most 50 items")
    return cleaned


class EventBase(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    activity_type: ActivityType
    wilaya: str = Field(examples=["Algiers"])
    commune: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    latitude: float = Field(ge=-90, le=90, examples=[36.7456])
    longitude: float = Field(ge=-180, le=180, examples=[3.0700])
    start_at: AwareDatetime = Field(examples=["2027-01-15T08:00:00+01:00"])
    end_at: AwareDatetime = Field(examples=["2027-01-15T12:00:00+01:00"])
    max_participants: int = Field(gt=0, le=10000)
    points_reward: int = Field(ge=0, le=10000)
    provided_supplies: ItemList = Field(default_factory=list, examples=[["Saplings", "Shovels", "Gloves"]])
    required_items: ItemList = Field(default_factory=list, examples=[["Water bottle", "Hat", "Closed shoes"]])

    _wilaya = field_validator("wilaya")(classmethod(lambda cls, v: validate_wilaya(v)))
    _items = field_validator("provided_supplies", "required_items")(classmethod(lambda cls, v: _clean_items(v)))

    @model_validator(mode="after")
    def _check_dates(self) -> "EventBase":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class EventCreate(EventBase):
    pass


class EventUpdate(BaseModel):
    """Partial update. Status may only move forward (upcoming -> ongoing -> completed);
    use POST /events/{id}/cancel to cancel."""

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    activity_type: ActivityType | None = None
    wilaya: str | None = None
    commune: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None
    max_participants: int | None = Field(default=None, gt=0, le=10000)
    points_reward: int | None = Field(default=None, ge=0, le=10000)
    provided_supplies: ItemList | None = None
    required_items: ItemList | None = None
    status: EventStatus | None = None

    _wilaya = field_validator("wilaya")(classmethod(lambda cls, v: validate_wilaya(v)))
    _items = field_validator("provided_supplies", "required_items")(classmethod(lambda cls, v: _clean_items(v)))

    @field_validator("status")
    @classmethod
    def _no_cancel_via_patch(cls, v: EventStatus | None) -> EventStatus | None:
        if v == EventStatus.CANCELLED:
            raise ValueError("Use POST /events/{event_id}/cancel to cancel an event")
        return v


class EventCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class EventRead(ORMModel):
    id: uuid.UUID
    created_by_admin_id: uuid.UUID
    title: str
    description: str
    activity_type: ActivityType
    wilaya: str
    commune: str | None
    address: str | None
    latitude: float
    longitude: float
    start_at: datetime
    end_at: datetime
    max_participants: int
    points_reward: int
    provided_supplies: list[str]
    required_items: list[str]
    status: EventStatus
    cancellation_reason: str | None
    created_at: datetime
    updated_at: datetime

    registered_count: int = 0
    spots_remaining: int = 0
    is_full: bool = False
    distance_km: float | None = Field(default=None, description="Present when lat/lng were given")


class EventDetail(EventRead):
    my_registration_status: RegistrationStatus | None = Field(
        default=None, description="Authenticated user's registration status for this event, if any"
    )
