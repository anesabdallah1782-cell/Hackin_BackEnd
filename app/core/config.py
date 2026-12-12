from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT_SECRET = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "Algeria Green Campaigns API"
    ENVIRONMENT: str = "development"  # development | test | production
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str 
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    JWT_SECRET_KEY: str = _INSECURE_DEFAULT_SECRET
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14

    # Comma-separated list of allowed origins, or "*"
    CORS_ORIGINS: str = "*"

    # Time zone used for monthly leaderboard boundaries
    APP_TIMEZONE: str = "Africa/Algiers"

    # Background task that advances event statuses by the clock (0 disables it)
    EVENT_STATUS_SYNC_SECONDS: int = 60

    # Citizens' suggestions: Keras model that classifies a photo as Dirty / Clean
    ML_MODEL_ENABLED: bool = True  # false: uploads are refused with 503 (used by tests)
    ML_MODEL_REPO_ID: str = "nonamelife/garbage-detection-model"
    ML_MODEL_FILENAME: str = "model.keras"
    ML_DIRTY_THRESHOLD: float = 0.5  # sigmoid output above this = Dirty
    MEDIA_DIR: str = "media"  # uploaded suggestion photos, served at /media
    MAX_UPLOAD_MB: int = 8

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.ENVIRONMENT == "production" and (
            self.JWT_SECRET_KEY == _INSECURE_DEFAULT_SECRET or len(self.JWT_SECRET_KEY) < 32
        ):
            raise ValueError("JWT_SECRET_KEY must be set to a strong value (>= 32 chars) in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
