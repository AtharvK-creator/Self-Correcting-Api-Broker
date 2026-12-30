"""Request authorization and transaction-local PostgreSQL isolation."""
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import get_current_user
from app.database import get_db
from app.models.application import Environment
from app.models.users import User, UserScope


def _apply_scope(session, transaction, connection):
    # A broker request can commit the observation before starting recovery.
    # Restore both the limited role and scope for every new transaction.
    if not transaction.nested:
        # Scope validation and transaction setup share a round trip. A missing
        # environment emits no row, so never run a handler on that connection.
        statement = """
            SELECT set_config('role', 'scap_runtime_' || md5(current_database()), true),
                   set_config('scap.current_app_id', CAST(application_id AS text), true),
                   set_config('scap.current_env_id', CAST(id AS text), true)
        """
        if session.info.get("graph_timeout"):
            statement += ", set_config('statement_timeout', '2000ms', true)"
        statement += " FROM environments WHERE application_id=:application_id AND id=:environment_id"
        if not connection.execute(text(statement), session.info["scope"]).first():
            raise HTTPException(403, "Invalid scope assignment")


def scope_of(db: AsyncSession):
    return db.info["scope"]


def check_role(request, role):
    if role == "ADMIN":
        return
    route = request.scope["route"].name
    if role in {"DEVELOPER", "REVIEWER", "VIEWER", "READ_ONLY"}:
        if request.method == "GET" and route not in {"patterns", "audit"}:
            return
        if role == "DEVELOPER" and route in {
            "import_spec", "broker_execute", "create_api", "patch_api", "submit_for_approval",
            "create_evaluation_run", "execute_run_endpoint", "execute_approved",
        }:
            return
        if role == "REVIEWER" and route in {"approve_candidate", "reject_candidate", "resolve_operation", "poll_operation"}:
            return
    raise HTTPException(403, "Role cannot perform this action")


async def bind_scope(request: Request, user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    check_role(request, user.role)
    pair = (user.default_application_id, user.default_environment_id)
    headers = [request.headers.getlist(k) for k in ("x-application-id", "x-environment-id")]
    if any(headers):
        if any(len(values) != 1 for values in headers):
            raise HTTPException(400, "Provide exactly one application and environment ID")
        try:
            requested = tuple(UUID(values[0]) for values in headers)
        except ValueError:
            raise HTTPException(400, "Invalid scope identifier") from None
        if requested != pair and not await db.get(UserScope, (user.id, *requested)):
            raise HTTPException(404, "Scope not found")
        pair = requested
    app_id, env_id = pair
    if not app_id or not env_id:
        raise HTTPException(403, "No scope assigned")
    scope = dict(application_id=app_id, environment_id=env_id)
    request.state.scope = scope
    db.info.update(scope=scope, actor_id=user.id)
    postgres = db.get_bind().dialect.name == "postgresql"
    if postgres:
        db.info["graph_timeout"] = request.scope["endpoint"].__module__ == "app.api.v1.graph"
        event.listen(db.sync_session, "after_begin", _apply_scope)
        conn = await db.connection()
        await conn.run_sync(lambda c: _apply_scope(db.sync_session, db.sync_session.get_transaction(), c))
    elif not await db.scalar(select(Environment.id).filter_by(id=env_id, application_id=app_id)):
        raise HTTPException(403, "Invalid scope assignment")
    yield scope
    # The session is request-owned. Keep the hook active through get_db's commit.

