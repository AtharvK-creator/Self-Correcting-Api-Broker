"""Grant or revoke additional environments from the trusted operator console."""
import argparse
import asyncio
import uuid

from sqlalchemy import select

from app.database import _get_session_factory
from app.models.application import Application, Environment
from app.models.recovery import AuditEvent
from app.models.users import User, UserScope


async def manage(db, action, user_id, application, environment):
    user = await db.get(User, user_id, with_for_update=True)
    env = await db.scalar(select(Environment).join(Application).where(
        Application.slug == application, Environment.name == environment))
    if user is None or env is None or action not in ("grant", "revoke"):
        raise ValueError("Invalid user, scope or operation")
    if env.id == user.default_environment_id:
        raise ValueError("Default assignment is separate from additional grants")
    scope = dict(application_id=env.application_id, environment_id=env.id)
    grant = await db.get(UserScope, (user.id, env.application_id, env.id))
    if action == "grant" and grant is None:
        db.add(UserScope(user_id=user.id, **scope))
    elif action == "revoke" and grant is not None:
        await db.delete(grant)
    else:
        return False
    db.add(AuditEvent(**scope, event_type="SCOPE_GRANTED" if action == "grant" else "SCOPE_REVOKED",
                      detail={"user_id": str(user.id), "role": user.role, "source": "local_console"}))
    return True


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["grant", "revoke"])
    parser.add_argument("--user-id", type=uuid.UUID, required=True)
    parser.add_argument("--application", required=True)
    parser.add_argument("--environment", required=True)
    args = parser.parse_args()
    try:
        async with _get_session_factory().begin() as db:
            changed = await manage(db, **vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print("Assignment updated" if changed else "No change")


if __name__ == "__main__":
    asyncio.run(main())
