import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import SuggestionStatus


class SuggestionRead(BaseModel):
    id: uuid.UUID
    citizen_id: uuid.UUID
    citizen_name: str
    location: str
    image_url: str = Field(description="Path of the photo, relative to the API host (e.g. /media/suggestions/…)")
    dirty_confidence: float = Field(
        description="Always 1.0 since Gemini answers YES / NO; older suggestions keep their 0..1 score"
    )
    status: SuggestionStatus
    event_id: uuid.UUID | None
    addressed_at: datetime | None
    created_at: datetime


class AddressSuggestionRequest(BaseModel):
    event_id: uuid.UUID = Field(description="The cleanup campaign organized for this place")
