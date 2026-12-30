"""Read-only Phase 1 through 5 validation. Run inside the backend with DATABASE_URL_SYNC."""
import os
import json

import psycopg2
from psycopg2 import sql

TABLES = """alembic_version apis api_endpoints api_parameters api_versions approval_requests
audit_events correction_candidates embedding_records evaluation_runs failure_events graph_edges
graph_nodes model_runs policies recovery_attempts recovery_cases request_events users applications
environments failure_patterns api_spec_imports user_scopes""".split()


def validate(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        revision = cur.fetchone()
        if revision not in (("0006_catalog_imports",), ("0007_embedding_freshness",)):
            raise ValueError("Unexpected Alembic revision")
        counts = {}
        for table in TABLES:
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table)))
            counts[table] = cur.fetchone()[0]
        cur.execute("""SELECT count(*) FROM pg_class c JOIN pg_policy p ON p.polrelid=c.oid
                         WHERE c.relnamespace='public'::regnamespace AND c.relrowsecurity
                         AND p.polname='scoped_access' AND p.polwithcheck IS NOT NULL""")
        if cur.fetchone() != (19,):
            raise ValueError("Missing scoped RLS policies")
        cur.execute("""SELECT 1 FROM pg_roles WHERE rolname='scap_runtime_' || md5(current_database())
                       AND NOT (rolsuper OR rolbypassrls OR rolcanlogin)""")
        if not cur.fetchone():
            raise ValueError("Missing restricted runtime role")
        checks = {
            "invalid patterns": """
                SELECT p.id FROM failure_patterns p
                LEFT JOIN graph_nodes n ON n.id=p.graph_node_id
                LEFT JOIN (SELECT failure_pattern_id, count(*) AS cnt FROM failure_events
                           GROUP BY 1) f ON f.failure_pattern_id=p.id
                LEFT JOIN (
                    SELECT e.target_node_id, sum(s.occurrence_count) AS inherited
                    FROM graph_edges e JOIN failure_patterns s ON s.graph_node_id=e.source_node_id
                    WHERE e.edge_type='MERGED_INTO' GROUP BY 1
                ) m ON m.target_node_id=n.id
                WHERE n.node_type IS DISTINCT FROM 'FAILURE_PATTERN'
                   OR n.external_id IS DISTINCT FROM p.fingerprint
                   OR p.occurrence_count <> coalesce(f.cnt,0) + coalesce(m.inherited,0)
                   OR (p.status='MERGED') IS DISTINCT FROM EXISTS (
                       SELECT FROM graph_edges WHERE source_node_id=n.id AND edge_type='MERGED_INTO')
                   OR EXISTS (SELECT FROM graph_edges WHERE target_node_id=n.id
                              AND edge_type='AFFECTS' AND evidence_count<>p.occurrence_count)
                   OR p.first_seen_at > p.last_seen_at
                   OR (SELECT count(*) FROM graph_edges e WHERE e.target_node_id=n.id
                       AND e.edge_type='AFFECTS') <> 1""",
            "unlinked failures with known API": """
                SELECT f.id FROM failure_events f JOIN request_events r ON f.request_event_id=r.id
                WHERE r.api_id IS NOT NULL AND f.failure_pattern_id IS NULL""",
            "missing scoped audit evidence": """
                SELECT e.id FROM graph_edges e
                LEFT JOIN audit_events a ON a.id::text=e.provenance->>'audit_id'
                    AND a.application_id=e.application_id AND a.environment_id=e.environment_id
                    AND a.event_type=CASE WHEN e.edge_type='MERGED_INTO' THEN 'PATTERN_MERGED'
                                          ELSE 'PATTERN_SPLIT' END
                WHERE e.edge_type IN ('MERGED_INTO','SPLIT_FROM') AND a.id IS NULL""",
            "invalid graph edges": """
                SELECT e.id FROM graph_edges e
                LEFT JOIN graph_nodes a ON a.id=e.source_node_id
                LEFT JOIN graph_nodes b ON b.id=e.target_node_id
                WHERE (a.application_id,a.environment_id) IS DISTINCT FROM
                      (b.application_id,b.environment_id) OR a.id IS NULL OR b.id IS NULL""",
            "unvalidated foreign keys": """
                SELECT oid FROM pg_constraint WHERE contype='f' AND NOT convalidated
                AND connamespace='public'::regnamespace""",
        }
        if revision == ("0007_embedding_freshness",):
            checks["invalid fresh embeddings"] = """
                SELECT s.graph_node_id FROM scap_embedding_status s
                JOIN embedding_records e ON e.graph_node_id=s.graph_node_id
                    AND e.model_name=s.model_name AND e.model_version=s.model_version
                WHERE NOT s.is_stale AND (s.dimension <> vector_dims(e.embedding)
                    OR e.source_revision IS DISTINCT FROM s.embedding_revision
                    OR e.space_id IS NULL OR e.generated_at IS NULL)"""
            cur.execute("SELECT count(*) FROM scap_embedding_status")
            if cur.fetchone()[0] != counts["graph_nodes"]:
                raise ValueError("Missing embedding status")
        for name, query in checks.items():
            cur.execute(query + " LIMIT 1")
            if cur.fetchone():
                raise ValueError(name)
        cur.execute("SELECT count(*) FROM failure_events WHERE failure_pattern_id IS NULL")
        counts["unclassified_history"] = cur.fetchone()[0]
        return counts


if __name__ == "__main__":
    with psycopg2.connect(os.environ["DATABASE_URL_SYNC"]) as conn:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        print(json.dumps(validate(conn), sort_keys=True))
