"""Fixed role → permission matrix. Roles are defined in code; custom roles are not supported."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    BRANCH_MANAGER = "branch_manager"
    OPERATOR = "operator"
    SECURITY_OFFICER = "security_officer"
    VIEWER = "viewer"


class Permission(StrEnum):
    ORGANIZATION_MANAGE = "organization:manage"
    BRANCH_READ = "branch:read"
    BRANCH_WRITE = "branch:write"
    USER_READ = "user:read"
    USER_WRITE = "user:write"
    CAMERA_READ = "camera:read"
    CAMERA_WRITE = "camera:write"
    VEHICLE_READ = "vehicle:read"
    VEHICLE_WRITE = "vehicle:write"
    RECOGNITION_READ = "recognition:read"
    RECOGNITION_SUBMIT = "recognition:submit"
    RECOGNITION_REVIEW = "recognition:review"
    AUDIT_READ = "audit:read"
    ACCESS_READ = "access:read"
    ACCESS_WRITE = "access:write"
    PARKING_READ = "parking:read"
    PARKING_WRITE = "parking:write"


P = Permission
_VIEWER = frozenset(
    {P.BRANCH_READ, P.CAMERA_READ, P.VEHICLE_READ, P.RECOGNITION_READ, P.ACCESS_READ, P.PARKING_READ}
)
_OPERATOR = _VIEWER | {P.RECOGNITION_SUBMIT, P.RECOGNITION_REVIEW}
_SECURITY = _OPERATOR | {P.VEHICLE_WRITE, P.AUDIT_READ, P.ACCESS_WRITE}
_MANAGER = _OPERATOR | {
    P.VEHICLE_WRITE,
    P.CAMERA_WRITE,
    P.USER_READ,
    P.ACCESS_WRITE,
    P.PARKING_WRITE,
}
_ADMIN = frozenset(Permission) - {P.ORGANIZATION_MANAGE}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(Permission),
    Role.ADMIN: _ADMIN,
    Role.BRANCH_MANAGER: frozenset(_MANAGER),
    Role.OPERATOR: frozenset(_OPERATOR),
    Role.SECURITY_OFFICER: frozenset(_SECURITY),
    Role.VIEWER: _VIEWER,
}

# A member may only manage members whose rank is strictly lower (owners may manage other owners).
ROLE_RANK: dict[Role, int] = {
    Role.OWNER: 40,
    Role.ADMIN: 30,
    Role.BRANCH_MANAGER: 20,
    Role.SECURITY_OFFICER: 10,
    Role.OPERATOR: 10,
    Role.VIEWER: 0,
}
