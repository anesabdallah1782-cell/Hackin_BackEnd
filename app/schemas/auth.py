from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import validate_wilaya

PHONE_PATTERN = r"^\+?[0-9]{9,15}$"


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN, examples=["+213555123456"])
    password: str = Field(min_length=8, max_length=128)
    wilaya: str = Field(examples=["Algiers", "16", "الجزائر"])
    commune: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _lower_email(cls, v: str) -> str:
        return v.lower()

    @field_validator("full_name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        return v.strip()

    @field_validator("wilaya")
    @classmethod
    def _wilaya(cls, v: str) -> str:
        return validate_wilaya(v)  # type: ignore[return-value]

    @field_validator("password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one letter and one digit")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email")
    @classmethod
    def _lower_email(cls, v: str) -> str:
        return v.lower()


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")
