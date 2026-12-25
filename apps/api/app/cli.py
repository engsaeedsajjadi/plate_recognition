"""Administration commands.

    python -m app.cli create-admin --email you@example.com --organization "My Company" --slug my-company

The password is read from a hidden prompt, or from ANPR_ADMIN_PASSWORD for unattended installs.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.database.models import AuditLog, Membership, Organization, User
from app.database.session import Database
from app.modules.identity.schemas import Email, Slug


async def create_admin(settings: Settings, email: str, password: str, organization: str, slug: str) -> None:
    db = Database(settings, pool_size=1)
    try:
        async with db.sessionmaker() as session:
            if await session.scalar(select(User.id).where(User.email == email)):
                raise SystemExit(f"A user with email {email} already exists; nothing was changed")
            org = await session.scalar(select(Organization).where(Organization.slug == slug))
            if org is None:
                org = Organization(name=organization, slug=slug)
                session.add(org)
            user = User(
                email=email,
                full_name=email.split("@")[0],
                password_hash=hash_password(password),
                is_superadmin=True,
            )
            session.add(user)
            await session.flush()
            session.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
            session.add(AuditLog(action="admin.bootstrapped", actor_id=user.id, organization_id=org.id))
            await session.commit()
    finally:
        await db.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="create the first platform administrator")
    admin.add_argument("--email", required=True)
    admin.add_argument("--organization", required=True)
    admin.add_argument("--slug", required=True)
    args = parser.parse_args(argv)
    try:
        email = TypeAdapter(Email).validate_python(args.email)
        slug = TypeAdapter(Slug).validate_python(args.slug)
    except ValidationError as exc:
        sys.exit(f"Invalid value: {exc.errors()[0]['msg']}")
    password = os.environ.get("ANPR_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"The password must have at least {MIN_PASSWORD_LENGTH} characters")
    asyncio.run(create_admin(get_settings(), email, password, args.organization, slug))
    print(f"Administrator {email} created")


if __name__ == "__main__":
    main()
