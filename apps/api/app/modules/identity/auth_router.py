"""Login, token rotation, logout and the current user."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.deps import IdentityDep, SessionDep, SettingsDep, audit, unauthorized
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.modules.identity.models import Membership, RefreshSession, User
from app.modules.identity.permissions import ROLE_PERMISSIONS, Role
from app.modules.identity.schemas import (
    LoginIn,
    MembershipOut,
    MeOut,
    PasswordChangeIn,
    RefreshIn,
    TokenOut,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["authentication"])


def _now() -> datetime:
    return datetime.now(UTC)


def _limit_keys(request: Request, email: str) -> list[tuple[str, int]]:
    """(redis key, multiplier). The per-address limit is looser: many users can share one address."""
    ip = request.client.host if request.client else "unknown"
    account = hashlib.sha256(f"{ip}|{email}".encode()).hexdigest()
    return [(f"login:fail:{account}", 1), (f"login:fail:ip:{ip}", 10)]


async def _consume(request: Request, settings: Settings, keys: list[tuple[str, int]]) -> None:
    """Count the attempt *before* checking the password, so parallel requests cannot pass together."""
    try:
        for key, factor in keys:
            async with request.app.state.redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, settings.login_lockout_s, nx=True)
                count, _ = await pipe.execute()
            if count > settings.login_max_failures * factor:
                raise AppError("too_many_attempts", "Too many failed attempts. Try later.", status_code=429)
    except RedisError as exc:  # fail closed: without the limiter, passwords could be guessed freely
        log.error("Login limiter unavailable", extra={"error": type(exc).__name__})
        raise AppError("unavailable", "Login is temporarily unavailable", status_code=503) from exc


def _issue(session: AsyncSession, settings: Settings, user_id: uuid.UUID, family_id: uuid.UUID) -> TokenOut:
    refresh = new_refresh_token()
    now = _now()
    session.add(
        RefreshSession(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_refresh_token(refresh),
            created_at=now,
            expires_at=now + timedelta(seconds=settings.refresh_token_ttl_s),
        )
    )
    return TokenOut(
        access_token=create_access_token(settings, user_id, family_id),
        refresh_token=refresh,
        expires_in=settings.access_token_ttl_s,
    )


async def _revoke(session: AsyncSession, *conditions) -> None:
    await session.execute(
        update(RefreshSession)
        .where(RefreshSession.revoked_at.is_(None), *conditions)
        .values(revoked_at=_now())
    )


@router.post("/login", response_model=TokenOut)
async def login(
    request: Request, response: Response, session: SessionDep, settings: SettingsDep, body: LoginIn
) -> TokenOut:
    keys = _limit_keys(request, body.email)
    await _consume(request, settings, keys)
    user = await session.scalar(select(User).where(User.email == body.email))
    valid = verify_password(body.password, user.password_hash if user else None)
    if not valid or user is None or not user.is_active:
        audit(session, request, "auth.login_failed", actor_id=user.id if user else None)
        await session.commit()
        raise AppError("invalid_credentials", "Email or password is incorrect", status_code=401)
    await request.app.state.redis.delete(keys[0][0])
    await request.app.state.redis.decr(keys[1][0])  # only failures count against the address
    user.last_login_at = _now()
    tokens = _issue(session, settings, user.id, uuid.uuid4())
    audit(session, request, "auth.login", actor_id=user.id)
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return tokens


@router.post("/refresh", response_model=TokenOut)
async def refresh(
    request: Request, response: Response, session: SessionDep, settings: SettingsDep, body: RefreshIn
) -> TokenOut:
    row = await session.scalar(
        select(RefreshSession)
        .where(RefreshSession.token_hash == hash_refresh_token(body.refresh_token))
        .with_for_update()
    )
    if row is None or row.revoked_at is not None or row.expires_at <= _now():
        raise unauthorized()
    if row.used_at is not None:
        # A rotated token came back: assume it was stolen and end the whole session.
        await _revoke(session, RefreshSession.family_id == row.family_id)
        audit(session, request, "auth.refresh_reuse_detected", actor_id=row.user_id)
        await session.commit()
        raise unauthorized()
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise unauthorized()
    row.used_at = _now()
    tokens = _issue(session, settings, user.id, row.family_id)
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return tokens


@router.post("/logout", status_code=204)
async def logout(request: Request, session: SessionDep, identity: IdentityDep) -> None:
    await _revoke(session, RefreshSession.family_id == identity.session_family_id)
    audit(session, request, "auth.logout", actor_id=identity.user.id)
    await session.commit()


@router.post("/password", status_code=204, summary="Change own password (ends all sessions)")
async def change_password(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    identity: IdentityDep,
    body: PasswordChangeIn,
) -> None:
    key = f"password:fail:{identity.user.id}"
    await _consume(request, settings, [(key, 1)])
    if not verify_password(body.current_password, identity.user.password_hash):
        raise AppError("invalid_credentials", "Current password is incorrect", status_code=400)
    await request.app.state.redis.delete(key)
    identity.user.password_hash = hash_password(body.new_password)
    await _revoke(session, RefreshSession.user_id == identity.user.id)
    audit(session, request, "auth.password_changed", actor_id=identity.user.id)
    await session.commit()


@router.get("/me", response_model=MeOut)
async def me(session: SessionDep, identity: IdentityDep) -> MeOut:
    user = identity.user
    memberships = await session.scalars(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.is_active)
        .options(selectinload(Membership.organization))
    )
    return MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_superadmin=user.is_superadmin,
        memberships=[
            MembershipOut(
                organization_id=m.organization_id,
                organization_name=m.organization.name,
                role=Role(m.role),
                branch_id=m.branch_id,
                permissions=sorted(ROLE_PERMISSIONS[Role(m.role)]),
            )
            for m in memberships
            if m.organization.is_active
        ],
    )
