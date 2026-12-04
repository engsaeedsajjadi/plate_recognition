from __future__ import annotations

import json
import logging

import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings
from app.core.logging import JsonFormatter, redact, request_id_var


def test_production_rejects_default_secret() -> None:
    with pytest.raises(ValidationError, match="ANPR_SECRET_KEY"):
        Settings(environment=Environment.PRODUCTION)


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS"):
        Settings(environment=Environment.PRODUCTION, secret_key="x" * 40, cors_origins=["*"])


def test_production_accepts_strong_secret() -> None:
    settings = Settings(environment=Environment.PRODUCTION, secret_key="x" * 40)
    assert settings.is_production


def test_cors_origins_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANPR_CORS_ORIGINS", "https://a.example, https://b.example")
    assert Settings().cors_origins == ["https://a.example", "https://b.example"]


def test_broker_defaults_to_redis() -> None:
    settings = Settings(redis_url="redis://cache:6379/2")
    assert settings.broker_url == "redis://cache:6379/2"
    assert settings.result_backend == "redis://cache:6379/2"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("rtsp://admin:Pa55word@10.0.0.5:554/stream1", "rtsp://admin:***@10.0.0.5:554/stream1"),
        ("postgresql+asyncpg://anpr:pw@db/anpr", "postgresql+asyncpg://anpr:***@db/anpr"),
        ("Authorization: Bearer eyJhbGciOi.abc.def", "Authorization: Bearer ***"),
        ("no secrets here", "no secrets here"),
    ],
)
def test_redact(raw: str, expected: str) -> None:
    assert redact(raw) == expected


def test_json_formatter_redacts_and_adds_request_id() -> None:
    record = logging.makeLogRecord(
        {
            "name": "test",
            "levelname": "INFO",
            "msg": "connecting to %s",
            "args": ("rtsp://u:p@cam/1",),
            "api_key": "k-123",
            "camera": {"url": "rtsp://u:p@cam/1", "password": "x"},
        }
    )
    token = request_id_var.set("rid-1")
    try:
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert payload["message"] == "connecting to rtsp://u:***@cam/1"
    assert payload["request_id"] == "rid-1"
    assert payload["api_key"] == "***"
    assert payload["camera"] == {"url": "rtsp://u:***@cam/1", "password": "***"}
