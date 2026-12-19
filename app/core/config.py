from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+asyncpg://english_reps:local-only@localhost:5432/english_reps"
    allowed_origins: list[str] = ["http://localhost:3007", "http://localhost:8080"]
    cookie_secure: bool = False
    session_days: int = Field(default=14, ge=1, le=90)
    auth_limit: int = Field(default=20, ge=1, le=1000)
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(default="gemini-2.5-flash", min_length=1, max_length=128)
    study_plan_limit: int = Field(default=10, ge=1, le=1000)

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def normalize_gemini_api_key(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        # Managed Postgres providers expose standard URLs; SQLAlchemy needs its
        # asyncpg driver name. Preserve encoded credentials without decoding them.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+asyncpg://" + value[len(prefix) :]
                break
        parts = urlsplit(value)
        query = [
            ("ssl" if key == "sslmode" else key, item)
            for key, item in parse_qsl(parts.query)
            if key != "channel_binding"
        ]
        return urlunsplit(parts._replace(query=urlencode(query)))

    @model_validator(mode="after")
    def validate_environment(self) -> "Settings":
        if not self.database_url.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg")
        if not self.allowed_origins:
            raise ValueError("At least one ALLOWED_ORIGINS entry is required")
        for origin in self.allowed_origins:
            parts = urlsplit(origin)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.netloc
                or parts.path
                or parts.query
                or parts.fragment
            ):
                raise ValueError("ALLOWED_ORIGINS must contain exact HTTP origins")
            if self.app_env == "production" and parts.scheme != "https":
                raise ValueError("Production origins require HTTPS")
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("Production cookies must be Secure")
        return self

    @property
    def session_cookie(self) -> str:
        return "__Host-er_session" if self.cookie_secure else "er_session"

    @property
    def csrf_cookie(self) -> str:
        return "__Host-er_csrf" if self.cookie_secure else "er_csrf"


@lru_cache
def get_settings() -> Settings:
    return Settings()
