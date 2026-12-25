from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.modules.identity.permissions import Role

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(value: str) -> str:
    value = value.strip().lower()
    if not _EMAIL.match(value):
        raise ValueError("not a valid email address")
    return value


Email = Annotated[str, StringConstraints(max_length=254), AfterValidator(_email)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")]
NewPassword = Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class RefreshIn(BaseModel):
    refresh_token: str = Field(max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=MAX_PASSWORD_LENGTH)
    new_password: NewPassword


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: Role
    branch_id: uuid.UUID | None
    permissions: list[str]


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_superadmin: bool
    memberships: list[MembershipOut]


class OrganizationIn(BaseModel):
    name: Name
    slug: Slug


class OrganizationPatch(BaseModel):
    name: Name | None = None
    is_active: bool | None = None


class OrganizationOut(Orm):
    id: uuid.UUID
    name: str
    slug: str
    is_active: bool
    created_at: datetime


class BranchIn(BaseModel):
    name: Name
    address: str | None = Field(default=None, max_length=500)


class BranchPatch(BaseModel):
    name: Name | None = None
    address: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class BranchOut(Orm):
    id: uuid.UUID
    name: str
    address: str | None
    is_active: bool
    created_at: datetime


class MemberIn(BaseModel):
    email: Email
    full_name: Name
    password: NewPassword
    role: Role
    branch_id: uuid.UUID | None = None


class MemberPatch(BaseModel):
    role: Role | None = None
    branch_id: uuid.UUID | None = None
    is_active: bool | None = None


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
    branch_id: uuid.UUID | None
    is_active: bool
    last_login_at: datetime | None


class AuditOut(Orm):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: uuid.UUID | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime
