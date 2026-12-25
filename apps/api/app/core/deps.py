"""Request dependencies: database session, authenticated principal and permission checks."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.modules.audit.models import AuditLog
from app.modules.identity.models import Membership, Organization, RefreshSession, User
from app.modules.identity.permissions import ROLE_PERMISSIONS, ROLE_RANK, Permission, Role

_bearer = HTTPBearer(auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in request.app.state.db.session():
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def unauthorized() -> AppError:
    return AppError("unauthorized", "Authentication is required", status_code=401)


def forbidden(message: str = "You do not have permission to do this") -> AppError:
    return AppError("forbidden", message, status_code=403)


def not_found(what: str) -> AppError:
    return AppError("not_found", f"{what} not found", status_code=404)


@dataclass(frozen=True)
class Identity:
    user: User
    session_family_id: uuid.UUID


async def get_identity(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Identity:
    claims = decode_access_token(settings, credentials.credentials) if credentials else None
    if claims is None:
        raise unauthorized()
    user_id, family_id = claims
    user = await session.get(User, user_id)
    # Logout and password changes revoke the family, which ends access tokens immediately.
    alive = await session.scalar(
        select(RefreshSession.id)
        .where(RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None))
        .limit(1)
    )
    if user is None or not user.is_active or alive is None:
        raise unauthorized()
    return Identity(user, family_id)


IdentityDep = Annotated[Identity, Depends(get_identity)]


def require_superadmin(identity: IdentityDep) -> User:
    if not identity.user.is_superadmin:
        raise forbidden()
    return identity.user


SuperadminDep = Annotated[User, Depends(require_superadmin)]


@dataclass(frozen=True)
class Principal:
    """A user acting inside one organisation."""

    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: Role
    branch_id: uuid.UUID | None
    is_superadmin: bool

    @property
    def rank(self) -> int:
        return 100 if self.is_superadmin else ROLE_RANK[self.role]

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]

    def check_branch(self, branch_id: uuid.UUID | None) -> None:
        if self.branch_id is not None and branch_id != self.branch_id:
            raise forbidden("Your access is limited to one branch")


async def get_principal(
    session: SessionDep,
    identity: IdentityDep,
    x_organization_id: Annotated[uuid.UUID | None, Header()] = None,
) -> Principal:
    user = identity.user
    stmt = (
        select(Membership)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user.id, Membership.is_active, Organization.is_active)
    )
    if x_organization_id is not None:
        stmt = stmt.where(Membership.organization_id == x_organization_id)
    memberships = list(await session.scalars(stmt.limit(2)))

    if user.is_superadmin:
        organization_id = x_organization_id or (
            memberships[0].organization_id if len(memberships) == 1 else None
        )
        if organization_id is None:
            raise AppError("organization_required", "Send the X-Organization-ID header", status_code=400)
        if await session.get(Organization, organization_id) is None:
            raise not_found("Organization")
        return Principal(user.id, organization_id, Role.OWNER, None, True)

    if not memberships:
        raise forbidden("You are not a member of this organization")
    if len(memberships) > 1:
        raise AppError("organization_required", "Send the X-Organization-ID header", status_code=400)
    m = memberships[0]
    return Principal(user.id, m.organization_id, Role(m.role), m.branch_id, False)


def require(permission: Permission) -> Callable[..., Principal]:
    def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.can(permission):
            raise forbidden()
        return principal

    return dependency


def Allowed(permission: Permission):
    return Annotated[Principal, Depends(require(permission))]


def audit(
    session: AsyncSession,
    request: Request,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    organization_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    details: dict | None = None,
) -> None:
    """Add an audit entry to the current transaction. Never put secrets in ``details``."""
    session.add(
        AuditLog(
            action=action,
            actor_id=actor_id,
            organization_id=organization_id,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
            ip_address=request.client.host if request.client else None,
        )
    )
