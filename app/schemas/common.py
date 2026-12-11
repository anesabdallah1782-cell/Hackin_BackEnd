from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class Message(BaseModel):
    message: str


def validate_wilaya(value: str | None) -> str | None:
    from app.core.wilayas import normalize_wilaya

    return None if value is None else normalize_wilaya(value)
