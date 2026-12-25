"""Organisations, branches, members and the audit log."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.deps import (
    Allowed,
    Principal,
    SessionDep,
    SuperadminDep,
    audit,
    forbidden,
    not_found,
)
from app.core.errors import AppError
from app.core.pagination import Limit, Offset, Page
from app.core.security import hash_password
from app.modules.audit.models import AuditLog
from app.modules.identity.models import Branch, Membership, Organization, User
from app.modules.identity.permissions import ROLE_RANK, Permission, Role
from app.modules.identity.schemas import (
    AuditOut,
    BranchIn,
    BranchOut,
    BranchPatch,
    MemberIn,
    MemberOut,
    MemberPatch,
    OrganizationIn,
    OrganizationOut,
    OrganizationPatch,
)

router = APIRouter()


async def commit_unique(session, message: str) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError("conflict", message, status_code=409) from exc


# --- organisations (platform super admin) -----------------------------------------------------------


@router.get("/organizations", response_model=list[OrganizationOut], tags=["organizations"])
async def list_organizations(session: SessionDep, _: SuperadminDep):
    return list(await session.scalars(select(Organization).order_by(Organization.name)))


@router.post("/organizations", response_model=OrganizationOut, status_code=201, tags=["organizations"])
async def create_organization(
    request: Request, session: SessionDep, admin: SuperadminDep, body: OrganizationIn
):
    org = Organization(id=uuid.uuid4(), name=body.name, slug=body.slug)
    session.add(org)
    audit(
        session,
        request,
        "organization.created",
        actor_id=admin.id,
        organization_id=org.id,
        target_type="organization",
        target_id=org.id,
    )
    await commit_unique(session, "An organization with this slug already exists")
    await session.refresh(org)
    return org


@router.patch("/organizations/{organization_id}", response_model=OrganizationOut, tags=["organizations"])
async def update_organization(
    request: Request,
    session: SessionDep,
    admin: SuperadminDep,
    organization_id: uuid.UUID,
    body: OrganizationPatch,
):
    org = await session.get(Organization, organization_id)
    if org is None:
        raise not_found("Organization")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in changes.items():
        setattr(org, key, value)
    audit(
        session,
        request,
        "organization.updated",
        actor_id=admin.id,
        organization_id=org.id,
        target_type="organization",
        target_id=org.id,
        details=changes,
    )
    await session.commit()
    await session.refresh(org)
    return org


# --- branches ------------------------------------------------------------------------------------


@router.get("/branches", response_model=list[BranchOut], tags=["branches"])
async def list_branches(session: SessionDep, principal: Allowed(Permission.BRANCH_READ)):
    stmt = select(Branch).where(Branch.organization_id == principal.organization_id)
    if principal.branch_id:
        stmt = stmt.where(Branch.id == principal.branch_id)
    return list(await session.scalars(stmt.order_by(Branch.name)))


@router.post("/branches", response_model=BranchOut, status_code=201, tags=["branches"])
async def create_branch(
    request: Request, session: SessionDep, principal: Allowed(Permission.BRANCH_WRITE), body: BranchIn
):
    principal.check_branch(None)
    branch = Branch(id=uuid.uuid4(), organization_id=principal.organization_id, **body.model_dump())
    session.add(branch)
    _audit(session, request, principal, "branch.created", "branch", branch.id)
    await commit_unique(session, "A branch with this name already exists")
    await session.refresh(branch)
    return branch


@router.patch("/branches/{branch_id}", response_model=BranchOut, tags=["branches"])
async def update_branch(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.BRANCH_WRITE),
    branch_id: uuid.UUID,
    body: BranchPatch,
):
    branch = await org_branch(session, principal, branch_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name", "") is None or changes.get("is_active", True) is None:
        raise AppError("invalid_request", "name and is_active cannot be null", status_code=422)
    for key, value in changes.items():
        setattr(branch, key, value)
    _audit(session, request, principal, "branch.updated", "branch", branch.id, changes)
    await commit_unique(session, "A branch with this name already exists")
    await session.refresh(branch)
    return branch


async def org_branch(session, principal: Principal, branch_id: uuid.UUID) -> Branch:
    """The branch if it belongs to the caller's organisation and branch scope."""
    branch = await session.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.organization_id == principal.organization_id)
    )
    if branch is None or (principal.branch_id and branch.id != principal.branch_id):
        raise not_found("Branch")
    return branch


def _audit(session, request, principal: Principal, action, target_type, target_id, details=None) -> None:
    audit(
        session,
        request,
        action,
        actor_id=principal.user_id,
        organization_id=principal.organization_id,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )


# --- members -------------------------------------------------------------------------------------


def _member_out(m: Membership) -> MemberOut:
    return MemberOut(
        user_id=m.user_id,
        email=m.user.email,
        full_name=m.user.full_name,
        role=Role(m.role),
        branch_id=m.branch_id,
        is_active=m.is_active,
        last_login_at=m.user.last_login_at,
    )


def _check_may_manage(principal: Principal, role: Role) -> None:
    """Block privilege escalation: only lower roles can be granted or changed (owners manage owners)."""
    owner = principal.is_superadmin or principal.role is Role.OWNER
    if not owner and ROLE_RANK[role] >= principal.rank:
        raise forbidden("You cannot manage a role equal to or above your own")


@router.get("/users", response_model=Page[MemberOut], tags=["users"])
async def list_members(
    session: SessionDep,
    principal: Allowed(Permission.USER_READ),
    limit: Limit = 50,
    offset: Offset = 0,
):
    conditions = [Membership.organization_id == principal.organization_id]
    if principal.branch_id:
        conditions.append(Membership.branch_id == principal.branch_id)
    total = await session.scalar(select(func.count()).select_from(Membership).where(*conditions)) or 0
    rows = await session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(*conditions)
        .order_by(User.email)
        .limit(limit)
        .offset(offset)
    )
    items = []
    for membership, user in rows:
        items.append(
            MemberOut(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=Role(membership.role),
                branch_id=membership.branch_id,
                is_active=membership.is_active,
                last_login_at=user.last_login_at,
            )
        )
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/users", response_model=MemberOut, status_code=201, tags=["users"])
async def create_member(
    request: Request, session: SessionDep, principal: Allowed(Permission.USER_WRITE), body: MemberIn
):
    _check_may_manage(principal, body.role)
    principal.check_branch(body.branch_id)
    if body.role is Role.BRANCH_MANAGER and body.branch_id is None:
        raise AppError("branch_required", "A branch manager needs a branch", status_code=422)
    if body.branch_id:
        await org_branch(session, principal, body.branch_id)
    user = User(
        id=uuid.uuid4(),
        email=body.email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
    )
    membership = Membership(
        user=user,
        organization_id=principal.organization_id,
        role=body.role.value,
        branch_id=body.branch_id,
        is_active=True,
    )
    session.add_all([user, membership])
    _audit(session, request, principal, "user.created", "user", user.id, {"role": body.role.value})
    await commit_unique(session, "A user with this email already exists")
    return _member_out(membership)


@router.patch("/users/{user_id}", response_model=MemberOut, tags=["users"])
async def update_member(
    request: Request,
    session: SessionDep,
    principal: Allowed(Permission.USER_WRITE),
    user_id: uuid.UUID,
    body: MemberPatch,
):
    membership = await session.scalar(
        select(Membership).where(
            Membership.user_id == user_id, Membership.organization_id == principal.organization_id
        )
    )
    if membership is None or (principal.branch_id and membership.branch_id != principal.branch_id):
        raise not_found("User")
    if user_id == principal.user_id:
        raise forbidden("You cannot change your own role or status")
    _check_may_manage(principal, Role(membership.role))
    changes = body.model_dump(exclude_unset=True)
    if changes.get("role", "") is None or changes.get("is_active", True) is None:
        raise AppError("invalid_request", "role and is_active cannot be null", status_code=422)
    role = body.role or Role(membership.role)
    branch_id = changes.get("branch_id", membership.branch_id)
    _check_may_manage(principal, role)
    principal.check_branch(branch_id)
    if role is Role.BRANCH_MANAGER and branch_id is None:
        raise AppError("branch_required", "A branch manager needs a branch", status_code=422)
    if branch_id:
        await org_branch(session, principal, branch_id)
    membership.role = role.value
    membership.branch_id = branch_id
    if body.is_active is not None:
        membership.is_active = body.is_active
    _audit(
        session,
        request,
        principal,
        "user.updated",
        "user",
        user_id,
        body.model_dump(mode="json", exclude_unset=True),
    )
    await session.commit()
    await session.refresh(membership, ["user"])
    return _member_out(membership)


# --- audit ---------------------------------------------------------------------------------------


@router.get("/audit-logs", response_model=Page[AuditOut], tags=["audit"])
async def list_audit_logs(
    session: SessionDep,
    principal: Allowed(Permission.AUDIT_READ),
    action: Annotated[str | None, Query(max_length=64)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    principal.check_branch(None)  # the log is organisation-wide
    conditions = [AuditLog.organization_id == principal.organization_id]
    if action:
        conditions.append(AuditLog.action == action)
    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = await session.scalars(
        select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    )
    return Page(items=[AuditOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)
