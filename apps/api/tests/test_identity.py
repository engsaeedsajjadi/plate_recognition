"""Authentication, permissions, tenant isolation, cameras and vehicles."""

from __future__ import annotations

import uuid
from pathlib import Path

import asyncpg
import pytest
from httpx import AsyncClient

from tests.conftest import ADMIN_PASSWORD, TEST_DATABASE_URL
from tests.helpers import V1, bearer, login, new_branch, new_member, new_tenant


@pytest.fixture
async def client(client_factory, tmp_path: Path):
    async with client_factory(
        recognition_execution="inline", storage_root=tmp_path, login_max_failures=3
    ) as c:
        await c._transport.app.state.redis.flushdb()  # type: ignore[attr-defined]
        yield c


async def sql(query: str, *args):
    conn = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
    try:
        return await conn.fetch(query, *args)
    finally:
        await conn.close()


async def email_of(client: AsyncClient, headers: dict) -> str:
    return (await client.get(f"{V1}/auth/me", headers=headers)).json()["email"]


@pytest.mark.parametrize(
    "path",
    [
        "branches",
        "users",
        "cameras",
        "vehicles",
        "audit-logs",
        "organizations",
        "auth/me",
        "recognition/results",
        "recognition/engine",
    ],
)
async def test_endpoints_require_authentication(client: AsyncClient, path: str) -> None:
    for headers in ({}, {"Authorization": "Bearer nonsense"}):
        response = await client.get(f"{V1}/{path}", headers=headers)
        assert response.status_code == 401, path


async def test_token_signed_with_another_key_is_rejected(client: AsyncClient) -> None:
    from app.core.security import create_access_token
    from tests.conftest import make_settings

    forged = create_access_token(make_settings(secret_key="x" * 40), uuid.uuid4(), uuid.uuid4())
    response = await client.get(f"{V1}/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


async def test_password_is_hashed_and_refresh_token_is_not_stored(client: AsyncClient) -> None:
    admin = await new_tenant(client)
    email = await email_of(client, admin)
    tokens = await login(client, email)
    (user,) = await sql("SELECT password_hash FROM users WHERE email = $1", email)
    assert user["password_hash"].startswith("$argon2")
    stored = await sql("SELECT token_hash FROM refresh_sessions")
    assert tokens["refresh_token"] not in {r["token_hash"] for r in stored}


async def test_refresh_rotates_and_reuse_ends_the_session(client: AsyncClient) -> None:
    admin = await new_tenant(client)
    first = await login(client, await email_of(client, admin))
    second = (await client.post(f"{V1}/auth/refresh", json={"refresh_token": first["refresh_token"]})).json()
    assert second["refresh_token"] != first["refresh_token"]
    reuse = await client.post(f"{V1}/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert reuse.status_code == 401
    after = await client.post(f"{V1}/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert after.status_code == 401
    assert (await client.get(f"{V1}/auth/me", headers=bearer(second))).status_code == 401


async def test_logout_and_password_change_end_sessions(client: AsyncClient) -> None:
    admin = await new_tenant(client)
    email = await email_of(client, admin)
    other = bearer(await login(client, email))
    assert (await client.post(f"{V1}/auth/logout", headers=admin)).status_code == 204
    assert (await client.get(f"{V1}/auth/me", headers=admin)).status_code == 401
    assert (await client.get(f"{V1}/auth/me", headers=other)).status_code == 200
    changed = await client.post(
        f"{V1}/auth/password",
        headers=other,
        json={"current_password": ADMIN_PASSWORD, "new_password": "another-long-password"},
    )
    assert changed.status_code == 204
    assert (await client.get(f"{V1}/auth/me", headers=other)).status_code == 401
    await login(client, email, "another-long-password")


async def test_login_is_rate_limited(client: AsyncClient) -> None:
    admin = await new_tenant(client)
    email = await email_of(client, admin)
    for _ in range(3):
        bad = await client.post(f"{V1}/auth/login", json={"email": email, "password": "wrong-password"})
        assert bad.status_code == 401
    blocked = await client.post(f"{V1}/auth/login", json={"email": email, "password": ADMIN_PASSWORD})
    assert blocked.status_code == 429


async def test_unknown_email_and_wrong_password_look_the_same(client: AsyncClient) -> None:
    admin = await new_tenant(client)
    email = await email_of(client, admin)
    a = await client.post(f"{V1}/auth/login", json={"email": email, "password": "wrong-password"})
    b = await client.post(
        f"{V1}/auth/login", json={"email": "nobody@example.test", "password": "wrong-password"}
    )
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


async def test_tenants_cannot_see_or_change_each_other(client: AsyncClient) -> None:
    a, b = await new_tenant(client), await new_tenant(client)
    branch = await new_branch(client, a, "HQ")
    _, member = await new_member(client, a, "viewer")
    camera = (
        await client.post(f"{V1}/cameras", headers=a, json={"branch_id": branch, "name": "gate"})
    ).json()
    vehicle = (await client.post(f"{V1}/vehicles", headers=a, json={"plate": "12ب34567"})).json()

    assert (await client.get(f"{V1}/branches", headers=b)).json() == []
    assert (await client.get(f"{V1}/cameras", headers=b)).json() == []
    assert (await client.get(f"{V1}/vehicles", headers=b)).json()["total"] == 0
    for method, path, body in [
        ("patch", f"branches/{branch}", {"name": "x"}),
        ("patch", f"users/{member['user_id']}", {"is_active": False}),
        ("get", f"cameras/{camera['id']}", None),
        ("patch", f"cameras/{camera['id']}", {"name": "x"}),
        ("get", f"vehicles/{vehicle['id']}", None),
        ("get", f"vehicles/{vehicle['id']}/history", None),
        ("post", "cameras", {"branch_id": branch, "name": "intruder"}),
    ]:
        response = await client.request(method, f"{V1}/{path}", headers=b, json=body)
        assert response.status_code == 404, (method, path, response.text)


async def test_organization_header_cannot_reach_a_foreign_tenant(client: AsyncClient) -> None:
    a, b = await new_tenant(client), await new_tenant(client)
    org_a = (await client.get(f"{V1}/auth/me", headers=a)).json()["memberships"][0]["organization_id"]
    member_b, _ = await new_member(client, b, "admin")
    response = await client.get(f"{V1}/vehicles", headers={**member_b, "X-Organization-ID": org_a})
    assert response.status_code == 403


async def test_roles_and_escalation(client: AsyncClient) -> None:
    owner = await new_tenant(client)
    branch = await new_branch(client, owner, "North")
    admin, _ = await new_member(client, owner, "admin")
    viewer, viewer_row = await new_member(client, owner, "viewer")
    manager, _ = await new_member(client, owner, "branch_manager", branch)

    assert (await client.get(f"{V1}/vehicles", headers=viewer)).status_code == 200
    denied = await client.post(f"{V1}/vehicles", headers=viewer, json={"plate": "12ب34567"})
    assert denied.status_code == 403
    assert (await client.get(f"{V1}/users", headers=viewer)).status_code == 403
    assert (await client.get(f"{V1}/organizations", headers=admin)).status_code == 403
    root = await new_tenant(client, superadmin=True)
    assert (await client.get(f"{V1}/organizations", headers=root)).status_code == 200

    for headers, role in ((admin, "owner"), (admin, "admin")):
        response = await client.post(
            f"{V1}/users",
            headers=headers,
            json={
                "email": f"x-{uuid.uuid4().hex}@example.test",
                "full_name": "x",
                "password": ADMIN_PASSWORD,
                "role": role,
            },
        )
        assert response.status_code == 403, role
    assert (await client.post(f"{V1}/users", headers=manager, json={})).status_code == 403
    response = await client.patch(
        f"{V1}/users/{viewer_row['user_id']}", headers=admin, json={"is_active": False}
    )
    assert response.status_code == 200
    assert (await client.get(f"{V1}/vehicles", headers=viewer)).status_code == 403
    assert (await client.get(f"{V1}/organizations", headers=viewer)).status_code == 403


async def test_branch_limited_member_sees_only_that_branch(client: AsyncClient) -> None:
    owner = await new_tenant(client)
    north, south = await new_branch(client, owner, "North"), await new_branch(client, owner, "South")
    for branch in (north, south):
        await client.post(f"{V1}/cameras", headers=owner, json={"branch_id": branch, "name": "gate"})
    manager, _ = await new_member(client, owner, "branch_manager", north)
    cameras = (await client.get(f"{V1}/cameras", headers=manager)).json()
    assert [c["branch_id"] for c in cameras] == [north]
    other = await client.post(f"{V1}/cameras", headers=manager, json={"branch_id": south, "name": "x"})
    assert other.status_code == 404


async def test_camera_credentials_are_write_only_and_encrypted(client: AsyncClient) -> None:
    owner = await new_tenant(client)
    branch = await new_branch(client, owner, "HQ")
    url = "rtsp://camuser:S3cretPass@10.0.0.5:554/stream1?token=abc"
    created = await client.post(
        f"{V1}/cameras", headers=owner, json={"branch_id": branch, "name": "gate", "stream_url": url}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["stream_address"] == "rtsp://10.0.0.5:554" and body["has_stream"] is True
    listing = await client.get(f"{V1}/cameras", headers=owner)
    for text in (created.text, listing.text):
        assert "S3cretPass" not in text and "camuser" not in text and "token=abc" not in text
    (row,) = await sql("SELECT stream_url_encrypted FROM cameras WHERE id = $1", uuid.UUID(body["id"]))
    assert "S3cretPass" not in row["stream_url_encrypted"]
    logs = await client.get(f"{V1}/audit-logs", headers=owner)
    assert "S3cretPass" not in logs.text
    bad = await client.post(
        f"{V1}/cameras",
        headers=owner,
        json={"branch_id": branch, "name": "b", "stream_url": "file:///etc/passwd?S3cretPass"},
    )
    assert bad.status_code == 422 and "S3cretPass" not in bad.text


async def test_vehicle_plates_are_normalised_and_unique_per_tenant(client: AsyncClient) -> None:
    a, b = await new_tenant(client), await new_tenant(client)
    created = await client.post(f"{V1}/vehicles", headers=a, json={"plate": "۱۲ ب ۳۴۵ - ۶۷"})
    assert created.status_code == 201 and created.json()["plate"] == "12ب34567"
    duplicate = await client.post(f"{V1}/vehicles", headers=a, json={"plate": "12ب34567"})
    assert duplicate.status_code == 409
    assert (await client.post(f"{V1}/vehicles", headers=b, json={"plate": "12ب34567"})).status_code == 201
    assert (await client.post(f"{V1}/vehicles", headers=a, json={"plate": "hello"})).status_code == 422
    found = await client.get(f"{V1}/vehicles", headers=a, params={"plate": "۳۴۵"})
    assert found.json()["total"] == 1


async def test_audit_log_is_append_only(client: AsyncClient) -> None:
    owner = await new_tenant(client)
    await new_branch(client, owner, "HQ")
    actions = [i["action"] for i in (await client.get(f"{V1}/audit-logs", headers=owner)).json()["items"]]
    assert "branch.created" in actions
    for statement in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"):
        with pytest.raises(asyncpg.PostgresError, match="append-only"):
            await sql(statement)
