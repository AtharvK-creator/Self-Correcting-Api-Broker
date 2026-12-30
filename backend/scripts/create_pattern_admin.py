"""Provision a scoped operator from a trusted, interactive backend shell."""
import argparse
import asyncio
import getpass
import uuid

from sqlalchemy import select

from app.api.v1.auth import RegisterRequest
from app.auth.jwt import hash_password
from app.database import _get_session_factory
from app.models.application import Application, Environment
from app.models.recovery import AuditEvent
from app.models.users import User


async def create(db, username, email, password, application, environment, role="ADMIN"):
    if role not in {"ADMIN", "REVIEWER", "DEVELOPER", "VIEWER"}:
        raise ValueError("Unknown role")
    account = RegisterRequest(username=username, email=email, password=password)
    env = await db.scalar(select(Environment).join(Application).where(
        Application.slug == application, Environment.name == environment))
    if env is None:
        raise ValueError("Unknown application or environment")
    existing = await db.scalar(select(User.id).where(
        (User.username == account.username) | (User.email == account.email)))
    if existing:
        raise ValueError("Username or email already exists")
    user = User(username=account.username, email=account.email, role=role,
                hashed_password=hash_password(account.password),
                default_application_id=env.application_id, default_environment_id=env.id)
    db.add(user)
    await db.flush()
    db.add(AuditEvent(application_id=env.application_id, environment_id=env.id,
                      correlation_id=uuid.uuid4(), event_type="PATTERN_ADMIN_CREATED" if role == "ADMIN" else "ACCOUNT_CREATED",
                      detail={"user_id": str(user.id), "source": "local_console"}))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("username", "email", "application", "environment"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--role", choices=["ADMIN", "REVIEWER", "DEVELOPER", "VIEWER"], default="ADMIN")
    args = parser.parse_args()
    password = getpass.getpass("New password (12+ characters, max 72 UTF-8 bytes): ")
    if password != getpass.getpass("Repeat password: "):
        parser.error("Passwords differ")
    try:
        async with _get_session_factory().begin() as db:
            await create(db, password=password, **vars(args))
    except ValueError:
        parser.error("Invalid account details, unknown scope or existing account")
    print("Scoped account created.")


if __name__ == "__main__":
    asyncio.run(main())
