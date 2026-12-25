"""Regression tests for problems found by the security test run."""

import asyncio
import struct
import zlib

import pytest

from ai.preprocessing import ImageDecodeError, decode_image
from tests.helpers import V1, new_member, new_tenant


def _png_header(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\0"))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize("side", [10_000, 30_000])
def test_huge_image_is_refused_from_its_header(side, monkeypatch):
    import cv2

    monkeypatch.setattr(cv2, "imdecode", lambda *a: pytest.fail("pixels were decoded"))
    with pytest.raises(ImageDecodeError) as error:
        decode_image(_png_header(side, side))
    assert error.value.code == "image_too_large"


async def test_bad_values_are_client_errors(client):
    admin = await new_tenant(client)
    cases = [
        await client.post(f"{V1}/branches", headers=admin, json={"name": "a\x00b"}),
        await client.post(f"{V1}/auth/login", json={"email": "a\x00@example.test", "password": "x"}),
        await client.get(f"{V1}/alerts", headers=admin, params={"offset": 10**30}),
        await client.get(f"{V1}/audit-logs", headers=admin, params={"action": "a\x00"}),
    ]
    assert [r.status_code for r in cases] == [422] * len(cases), [r.text for r in cases]


async def test_parallel_password_guessing_is_limited(client):
    body = {"email": "nobody-parallel@example.test", "password": "wrong-password"}
    codes = [
        r.status_code
        for r in await asyncio.gather(*[client.post(f"{V1}/auth/login", json=body) for _ in range(20)])
    ]
    assert codes.count(401) <= 5 and codes.count(429) >= 15, codes


async def test_current_password_guessing_is_limited(client):
    admin = await new_tenant(client)
    member, _ = await new_member(client, admin, "viewer")
    body = {"current_password": "not-the-password", "new_password": "another-long-password"}
    codes = [
        (await client.post(f"{V1}/auth/password", headers=member, json=body)).status_code for _ in range(7)
    ]
    assert codes == [400] * 5 + [429] * 2


async def test_edge_endpoint_reveals_nothing_without_a_key(client):
    assert (await client.post(f"{V1}/edge/events", json={})).status_code == 401


def test_server_folders_are_not_shown_to_clients():
    from app.modules.recognition.engine import public_message

    assert (
        public_message("model file not found: /srv/app/models/plate.weights")
        == "model file not found: plate.weights"
    )
    assert (
        public_message(r"model file not found: C:\app\models\plate.weights")
        == "model file not found: plate.weights"
    )
