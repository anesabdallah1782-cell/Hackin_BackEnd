import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import RegistrationStatus
from app.schemas.common import ORMModel


class RegistrationRead(ORMModel):
    id: uuid.UUID
    event_id: uuid.UUID
    citizen_id: uuid.UUID
    status: RegistrationStatus
    registered_at: datetime
    cancelled_at: datetime | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None


class RegistrationResult(BaseModel):
    registration: RegistrationRead
    registered_count: int
    spots_remaining: int


class AttendeeRead(BaseModel):
    registration_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    wilaya: str
    commune: str | None
    status: RegistrationStatus
    registered_at: datetime
    verified_by: uuid.UUID | None
    verified_at: datetime | None


class AttendeeList(BaseModel):
    event_id: uuid.UUID
    max_participants: int
    counts: dict[RegistrationStatus, int]
    items: list[AttendeeRead]


class VerifyAttendanceRequest(BaseModel):
    user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000, description="Citizens who attended")
    no_show_user_ids: list[uuid.UUID] = Field(
        default_factory=list, max_length=2000, description="Registered citizens who did not show up"
    )

    @model_validator(mode="after")
    def _validate(self) -> "VerifyAttendanceRequest":
        self.user_ids = list(dict.fromkeys(self.user_ids))
        self.no_show_user_ids = list(dict.fromkeys(self.no_show_user_ids))
        if not self.user_ids and not self.no_show_user_ids:
            raise ValueError("Provide at least one of user_ids or no_show_user_ids")
        overlap = set(self.user_ids) & set(self.no_show_user_ids)
        if overlap:
            raise ValueError(f"User ids cannot be both attended and no-show: {sorted(map(str, overlap))}")
        return self


class SkippedUser(BaseModel):
    user_id: uuid.UUID
    reason: str


class VerifyAttendanceResult(BaseModel):
    event_id: uuid.UUID
    points_per_attendee: int
    verified: list[uuid.UUID] = Field(description="Newly verified; points awarded")
    already_verified: list[uuid.UUID] = Field(description="Were already verified; no points re-awarded")
    marked_no_show: list[uuid.UUID]
    skipped: list[SkippedUser]
    total_points_awarded: int
