"""Exercise real Alembic revisions only on a fresh, randomly named database."""
import os
import subprocess
import uuid
from contextlib import closing

import psycopg2
import pytest
from psycopg2 import sql

from scripts.validate_v2_migration import validate

url = os.getenv("DATABASE_URL_SYNC", "")
pytestmark = pytest.mark.skipif(
    os.getenv("APP_ENV") != "testing" or not url.endswith("/broker_test"),
    reason="requires isolated Compose test database")


def test_migration_round_trip():
    name = "scap_qa_" + uuid.uuid4().hex
    env = {key: value.removesuffix("broker_test") + name for key, value in os.environ.items()
           if key in ("DATABASE_URL", "DATABASE_URL_SYNC")}

    def migrate(direction, rev, *, blocked=False):
        result = subprocess.run(["alembic", direction, rev], env={**os.environ, **env},
                                capture_output=True, text=True)
        if blocked:
            assert result.returncode and "cannot represent versioned fingerprints" in result.stderr
        else:
            assert result.returncode == 0, result.stderr

    with closing(psycopg2.connect(url)) as admin:
        admin.autocommit = True
        with admin.cursor() as ctl:
            ctl.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            try:
                migrate("upgrade", "head")
                migrate("downgrade", "0001_initial_schema")
                with closing(psycopg2.connect(env["DATABASE_URL_SYNC"])) as conn:
                    conn.autocommit = True
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO apis (name, base_url, registered_host)
                            VALUES ('test','https://example.org','example.org');
                            INSERT INTO request_events (correlation_id,api_id,method,url)
                            SELECT uuid_generate_v4(),id,'GET','https://example.org/orders/25'
                            FROM apis CROSS JOIN generate_series(1,3);
                            INSERT INTO failure_events
                                (request_event_id,correlation_id,failure_class,failure_signature,http_status)
                            SELECT id,correlation_id,'RATE_LIMIT','signature',429 FROM request_events;
                            INSERT INTO recovery_cases
                                (api_id,failure_signature,context_signature,correction,source)
                            SELECT id,'signature','context','{}','DETERMINISTIC' FROM apis;
                            INSERT INTO recovery_attempts
                                (correlation_id, failure_event_id, recovery_case_id, outcome)
                            SELECT f.correlation_id,f.id,c.id,'SUCCESS'
                            FROM failure_events f CROSS JOIN recovery_cases c LIMIT 1;
                            INSERT INTO graph_nodes(node_type,external_id,label)
                            VALUES ('REQUEST_CONTEXT','context','historical');
                        """)
                        cur.execute("SELECT id,correlation_id,created_at FROM failure_events ORDER BY id")
                        original = cur.fetchall()
                        migrate("upgrade", "head")
                        counts = validate(conn)
                        assert counts["failure_patterns"] == 1
                        assert counts["failure_events"] == 3
                        cur.execute("SELECT id,correlation_id,created_at FROM failure_events ORDER BY id")
                        assert cur.fetchall() == original
                        cur.execute("""
                            SELECT p.occurrence_count, e.name, p.first_seen_at, p.last_seen_at
                            FROM failure_patterns p JOIN environments e ON p.environment_id=e.id
                            JOIN recovery_cases c ON c.failure_pattern_id=p.id
                        """)
                        times = [r[2] for r in original]
                        assert cur.fetchall() == [(3, "legacy_unclassified", min(times), max(times))]
                        migrate("downgrade", "0002_scap_v2_intelligence", blocked=True)
                        assert validate(conn) == counts
            finally:
                ctl.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
