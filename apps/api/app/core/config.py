"""Application settings, loaded from environment variables (prefix ``ANPR_``) and an optional ``.env``."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]
_INSECURE_DEFAULT_SECRET = "change-me-development-only"  # noqa: S105 - rejected outside development


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ANPR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Plate Recognition Enterprise"
    environment: Environment = Environment.DEVELOPMENT
    api_prefix: str = "/api/v1"
    git_commit: str | None = None

    # --- security -----------------------------------------------------------
    secret_key: SecretStr = SecretStr(_INSECURE_DEFAULT_SECRET)
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    enable_docs: bool = True

    # --- infrastructure -----------------------------------------------------
    database_url: str = "postgresql+asyncpg://anpr@localhost:5432/anpr"  # set ANPR_DATABASE_URL
    database_pool_size: int = Field(default=10, ge=1, le=200)
    database_echo: bool = False
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    # --- health checks ------------------------------------------------------
    health_check_timeout_s: float = Field(default=2.0, gt=0, le=30)
    health_check_worker: bool = True

    # --- storage ------------------------------------------------------------
    storage_root: Path = REPO_ROOT / "var" / "storage"

    # --- logging ------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_production_safety(self) -> Settings:
        if self.environment is Environment.PRODUCTION:
            secret = self.secret_key.get_secret_value()
            if secret == _INSECURE_DEFAULT_SECRET or len(secret) < 32:
                raise ValueError(
                    "ANPR_SECRET_KEY must be set to a random value of at least 32 characters in production"
                )
            if "*" in self.cors_origins:
                raise ValueError("ANPR_CORS_ORIGINS must not contain '*' in production")
        return self

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
