"""One-shot production migration. Only this job receives both DB credentials."""
import os
import re
import subprocess

import psycopg2
from psycopg2 import sql

from app.config import get_settings
from scripts.validate_v2_migration import validate


def migrate():
    settings = get_settings()
    password = os.environ["APP_PASSWORD"]
    if settings.app_env != "production" or not re.fullmatch("[a-f0-9]{64}", password):
        raise ValueError("Expected production configuration and a generated app password")
    with psycopg2.connect(settings.database_url_sync) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(125042), current_database()")
        if cursor.fetchone() != (True, "scap"):
            raise RuntimeError("Unexpected database or concurrent release")
        conn.commit()
        subprocess.run(["alembic", "upgrade", "head"], check=True)
        cursor.execute("SELECT 'scap_runtime_' || md5(current_database())")
        role = sql.Identifier(cursor.fetchone()[0])
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='scap_web'")
        if not cursor.fetchone():
            cursor.execute("CREATE ROLE scap_web NOLOGIN NOINHERIT")
        cursor.execute("ALTER ROLE scap_web LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                       "NOBYPASSRLS NOREPLICATION PASSWORD %s", (password,))
        cursor.execute(sql.SQL("GRANT {} TO scap_web WITH INHERIT FALSE").format(role))
        cursor.execute("GRANT SELECT ON users, user_scopes, applications, environments, alembic_version TO scap_web")
        cursor.execute("SELECT has_table_privilege('scap_web','request_events','SELECT')")
        if cursor.fetchone()[0]:
            raise RuntimeError("Unscoped runtime permissions detected")
        validate(conn)
    print("Migration and runtime permission checks passed")


if __name__ == "__main__":
    migrate()
