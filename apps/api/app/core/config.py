"""Application settings, loaded from environment variables (prefix ``ANPR_``) and an optional ``.env``."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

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
    encryption_key: SecretStr | None = None
    """Protects stored camera stream URLs. Falls back to a key derived from ``secret_key``."""
    access_token_ttl_s: int = Field(default=900, ge=60, le=3600)
    refresh_token_ttl_s: int = Field(default=14 * 86400, ge=3600, le=90 * 86400)
    login_max_failures: int = Field(default=5, ge=1, le=100)
    login_lockout_s: int = Field(default=900, ge=10, le=86400)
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

    # --- recognition --------------------------------------------------------
    # worker: inference runs in Celery workers (models are never loaded in the API process).
    # inline: inference runs in the API process thread pool (small single-machine installs, tests).
    recognition_execution: Literal["worker", "inline"] = "worker"
    recognition_wait_s: float = Field(default=20.0, ge=0, le=120)
    """How long POST /recognition/image waits for the result before answering 202."""
    upload_max_bytes: int = Field(default=15 * 1024 * 1024, ge=1024)
    upload_max_pixels: int = Field(default=40_000_000, ge=10_000)

    detector_backend: Literal["darknet", "onnx"] = "darknet"
    detector_cfg: Path | None = None
    """Darknet cfg; defaults to the bundled ai/models/yolov3-license-plate/yolov3-license-plate.cfg."""
    detector_weights: Path | None = None
    """Darknet .weights or .onnx file; defaults to ai/models/yolov3-license-plate/<name>.weights."""
    detector_onnx_layout: Literal["yolov8", "yolov5"] = "yolov8"
    detector_input_size: int = Field(default=416, ge=32, le=2048, multiple_of=32)
    detector_confidence: float = Field(default=0.5, gt=0, lt=1)
    detector_iou: float = Field(default=0.4, gt=0, lt=1)
    ocr_model: str = "hezarai/crnn-fa-64x256-license-plate-recognition"
    ocr_cache_dir: str | None = None
    ocr_resize_mode: Literal["letterbox", "stretch", "none"] = "letterbox"
    inference_device: Literal["cpu", "cuda"] = "cpu"
    policy_auto_accept: float = Field(default=0.85, ge=0, le=1)
    policy_review: float = Field(default=0.5, ge=0, le=1)

    # --- traffic ------------------------------------------------------------
    timezone: str = "Asia/Tehran"
    """Time zone of access-rule hours and of "today" in statistics."""
    event_dedupe_s: int = Field(default=30, ge=0, le=3600)
    """A repeated sighting of a plate by the same camera within this window is not a new passage."""
    camera_interval_s: float = Field(default=0.5, ge=0.05, le=10)
    camera_min_reads: int = Field(default=3, ge=1, le=20)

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

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone {value!r}") from exc
        return value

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
