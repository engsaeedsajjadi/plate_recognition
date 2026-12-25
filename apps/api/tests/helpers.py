"""Create isolated tenants and signed-in users for tests."""

from __future__ import annotations

import uuid

import asyncpg
from httpx import AsyncClient

from app.cli import create_admin
from tests.conftest import ADMIN_PASSWORD, TEST_DATABASE_URL, make_settings

V1 = "/api/v1"


async def login(client: AsyncClient, email: str, password: str = ADMIN_PASSWORD) -> dict:
    response = await client.post(f"{V1}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def bearer(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def new_tenant(client: AsyncClient, *, superadmin: bool = False) -> dict[str, str]:
    """A new organisation with its owner; returns that user's auth headers."""
    tag = uuid.uuid4().hex[:10]
    email = f"admin-{tag}@example.test"
    await create_admin(make_settings(), email, ADMIN_PASSWORD, f"Org {tag}", f"org-{tag}")
    if not superadmin:
        conn = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
        try:
            await conn.execute("UPDATE users SET is_superadmin = false WHERE email = $1", email)
        finally:
            await conn.close()
    return bearer(await login(client, email))


async def new_member(
    client: AsyncClient, admin: dict[str, str], role: str, branch_id: str | None = None
) -> tuple[dict[str, str], dict]:
    email = f"{role}-{uuid.uuid4().hex[:10]}@example.test"
    response = await client.post(
        f"{V1}/users",
        headers=admin,
        json={
            "email": email,
            "full_name": role,
            "password": ADMIN_PASSWORD,
            "role": role,
            "branch_id": branch_id,
        },
    )
    assert response.status_code == 201, response.text
    return bearer(await login(client, email)), response.json()


async def new_branch(client: AsyncClient, admin: dict[str, str], name: str) -> str:
    response = await client.post(f"{V1}/branches", headers=admin, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]
