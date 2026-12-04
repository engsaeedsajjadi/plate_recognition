from __future__ import annotations

from fastapi import APIRouter
from httpx import AsyncClient

from app.core.errors import AppError
from app.main import create_app
from tests.conftest import make_settings


async def test_security_headers_present(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"].startswith("default-src 'none'")
    assert "strict-transport-security" not in response.headers  # only in production


async def test_request_id_generated_and_echoed(client: AsyncClient) -> None:
    generated = await client.get("/api/v1/health/live")
    assert len(generated.headers["x-request-id"]) == 32

    echoed = await client.get("/api/v1/health/live", headers={"X-Request-ID": "abc-123"})
    assert echoed.headers["x-request-id"] == "abc-123"


async def test_unsafe_request_id_is_replaced(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/live", headers={"X-Request-ID": "bad id\r\nx: y"})
    assert response.headers["x-request-id"] != "bad id\r\nx: y"
    assert len(response.headers["x-request-id"]) == 32


async def test_not_found_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-404"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Not Found", "details": None, "request_id": "req-404"}
    }


async def test_app_error_and_unhandled_error(client_factory) -> None:
    app = create_app(make_settings())
    router = APIRouter()

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("internal detail that must not leak")

    @router.get("/domain")
    async def domain() -> None:
        raise AppError("plate_invalid", "Plate is invalid", status_code=422, details={"field": "plate"})

    @router.get("/typed")
    async def typed(limit: int) -> dict[str, int]:
        return {"limit": limit}

    app.include_router(router)

    async with client_factory(app=app) as client:
        boom = await client.get("/boom")
        assert boom.status_code == 500
        assert boom.json()["error"]["code"] == "internal_error"
        assert "internal detail" not in boom.text

        dom = await client.get("/domain")
        assert dom.status_code == 422
        assert dom.json()["error"] == {
            "code": "plate_invalid",
            "message": "Plate is invalid",
            "details": {"field": "plate"},
            "request_id": dom.headers["x-request-id"],
        }

        bad = await client.get("/typed", params={"limit": "x"})
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "validation_error"
        assert bad.json()["error"]["details"][0]["loc"] == ["query", "limit"]


async def test_cors_only_for_configured_origins(client_factory) -> None:
    async with client_factory(cors_origins=["https://dashboard.example.com"]) as client:
        allowed = await client.get("/api/v1/health/live", headers={"Origin": "https://dashboard.example.com"})
        denied = await client.get("/api/v1/health/live", headers={"Origin": "https://evil.example.com"})
    assert allowed.headers["access-control-allow-origin"] == "https://dashboard.example.com"
    assert "access-control-allow-origin" not in denied.headers


async def test_docs_can_be_disabled(client_factory) -> None:
    async with client_factory(enable_docs=False) as client:
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/api/v1/openapi.json")).status_code == 404
