"""Phase 1 pattern integrity and evidence-preserving legacy conversion."""
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.orm import Session

from app.failures.fingerprint import digest, normalized_path
from app.failures.patterns import link_case, upsert_pattern
from app.models.events import FailureEvent, FailurePattern, RequestEvent
from app.models.registry import Api
from app.models.recovery import RecoveryCase

revision = "0003_pattern_integrity"
down_revision = "0002_scap_v2_intelligence"

SCOPED = ("apis", "graph_nodes", "graph_edges", "request_events", "failure_events",
          "recovery_cases", "recovery_attempts", "policies", "approval_requests", "audit_events")
SCOPE = ["application_id", "environment_id"]


def legacy_rows(db):
    # Close each result before issuing further DDL on failure_events.
    query = (sa.select(FailureEvent, RequestEvent, Api)
             .join(RequestEvent, FailureEvent.request_event_id == RequestEvent.id)
             .join(Api, RequestEvent.api_id == Api.id)
             .where(FailureEvent.failure_pattern_id.is_(None))
             .order_by(FailureEvent.id).limit(500))
    last = None
    while True:
        page = db.execute(query if last is None else query.where(FailureEvent.id > last)).all()
        if not page:
            break
        last = page[-1][0].id
        yield from page


def backfill(db):
    # Old requests lack a verified v1 shape. Keep them in a distinct namespace.
    # A context node alone is not evidence of an occurrence.
    for event, req, api in legacy_rows(db):
        scope = {key: getattr(req, key) for key in SCOPE}
        if any(getattr(obj, key) != val for obj in (event, api) for key, val in scope.items()):
            raise ValueError("Historical event has conflicting ownership")
        path = normalized_path(req.url)
        fp = "legacy_v1_" + digest([str(v) for v in (
            *scope.values(), api.id, req.endpoint_id, req.method, path, event.failure_class,
            event.http_status, event.failure_signature, req.request_context.get("schema_signature"))])
        pattern = upsert_pattern(
            db, scope, fingerprint=fp, api_id=api.id, endpoint_id=req.endpoint_id,
            method=req.method, path=path, failure_class=event.failure_class,
            status=event.http_status, seen=event.created_at, historical=True)
        event.failure_pattern_id = pattern.id
        db.flush()

    # Only direct, successful recovery evidence can establish a historical resolution.
    matches = db.execute(sa.text("""
        SELECT a.recovery_case_id, (array_agg(DISTINCT f.failure_pattern_id))[1]
        FROM recovery_attempts a JOIN failure_events f ON a.failure_event_id=f.id
        WHERE a.outcome='SUCCESS' AND a.recovery_case_id IS NOT NULL
        GROUP BY a.recovery_case_id
        HAVING count(DISTINCT f.failure_pattern_id)=1 AND bool_and(f.failure_pattern_id IS NOT NULL)
    """)).all()
    for case_id, pattern_id in matches:
        case = db.get(RecoveryCase, case_id)
        if case.failure_pattern_id is None:
            link_case(db, db.get(FailurePattern, pattern_id), case)
    db.flush()


BUILTINS = {
    "parameter_rename": "Known parameter rename is auto-eligible",
    "remove_optional_field": "Removing optional unsupported field is auto-eligible",
    "retry_after": "Provider-approved retry-after is auto-eligible",
}


def seed(action, description):
    return dict(id=uuid.uuid5(uuid.NAMESPACE_URL, "scap:0003:" + action),
                app=uuid.UUID(int=1), legacy=uuid.UUID(int=2), env=uuid.UUID(int=3),
                action=action, description=description)


def upgrade():
    op.add_column("approval_requests", sa.Column("justification", sa.Text(), nullable=False, server_default=""))
    op.alter_column("failure_patterns", "fingerprint", type_=sa.String(80))
    op.create_unique_constraint("uq_environment_owner", "environments", ["application_id", "id"])
    for table in (*SCOPED, "failure_patterns", "api_spec_imports"):
        if table in SCOPED:
            # Only restore entirely unknown scope. Partial ownership requires review.
            op.execute(f"""UPDATE {table} SET application_id='{uuid.UUID(int=1)}',
                       environment_id='{uuid.UUID(int=2)}'
                       WHERE application_id IS NULL AND environment_id IS NULL""")
            for key in SCOPE:
                op.alter_column(table, key, nullable=False)
        op.create_foreign_key(f"fk_{table}_scope", table, "environments",
                              SCOPE, ["application_id", "id"])
    for table in ("graph_nodes", "failure_patterns", "apis", "request_events"):
        op.create_unique_constraint(f"uq_{table}_scope_id", table, SCOPE + ["id"])
    for table, col, parent in LINKS:
        op.create_foreign_key(f"fk_{table}_{col}_scope", table, parent,
                              SCOPE + [col], SCOPE + ["id"])
    op.drop_constraint("failure_patterns_graph_node_id_fkey", "failure_patterns", type_="foreignkey")
    op.create_foreign_key("failure_patterns_graph_node_id_fkey", "failure_patterns", "graph_nodes",
                          ["graph_node_id"], ["id"], ondelete="RESTRICT")
    op.alter_column("failure_patterns", "graph_node_id", nullable=False)
    op.create_check_constraint("ck_positive_count", "failure_patterns", "occurrence_count > 0")
    # Seed only the initial default scope. A legacy customization or disabled
    # rule must never grant new automatic authority in another environment.
    for action, description in BUILTINS.items():
        op.get_bind().execute(sa.text("""
            INSERT INTO policies(id, application_id, environment_id, action_type, tier, description)
            SELECT :id, application_id, :env, action_type, tier, description
            FROM policies WHERE application_id=:app AND environment_id=:legacy
            AND action_type=:action AND tier='AUTO_ELIGIBLE' AND description=:description
            AND is_active AND created_at=updated_at
            ON CONFLICT DO NOTHING
        """), seed(action, description))
    op.create_index("uq_pattern_affected_endpoint", "graph_edges", ["target_node_id"],
                    unique=True, postgresql_where=sa.text("edge_type='AFFECTS'"))
    with Session(bind=op.get_bind()) as db:
        backfill(db)
        db.commit()
    # Historical records without an API cannot safely be classified. Preserve
    # them but require a pattern on every subsequent failure insert.
    op.execute("""
        ALTER TABLE failure_events ADD CONSTRAINT ck_new_event_pattern
        CHECK (failure_pattern_id IS NOT NULL) NOT VALID
    """)
    if not op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM failure_events WHERE failure_pattern_id IS NULL)")):
        op.execute("ALTER TABLE failure_events VALIDATE CONSTRAINT ck_new_event_pattern")



LINKS = [
    ("graph_edges", "source_node_id", "graph_nodes"),
    ("graph_edges", "target_node_id", "graph_nodes"),
    ("failure_patterns", "graph_node_id", "graph_nodes"),
    ("failure_patterns", "api_id", "apis"),
    ("failure_events", "failure_pattern_id", "failure_patterns"),
    ("failure_events", "request_event_id", "request_events"),
    ("recovery_cases", "failure_pattern_id", "failure_patterns"),
    ("recovery_cases", "graph_node_id", "graph_nodes"),
    ("request_events", "api_id", "apis"),
]


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM failure_patterns WHERE length(fingerprint)>64)")):
        raise RuntimeError("0002 cannot represent versioned fingerprints. Restore a verified snapshot instead.")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM approval_requests WHERE justification <> '')")):
        raise RuntimeError("Downgrade would lose approval evidence")
    for action, description in BUILTINS.items():
        op.get_bind().execute(sa.text("""
            DELETE FROM policies WHERE id=:id AND application_id=:app AND environment_id=:env
            AND action_type=:action AND tier='AUTO_ELIGIBLE' AND description=:description
            AND is_active AND created_at=updated_at
        """), seed(action, description))
    op.drop_constraint("ck_new_event_pattern", "failure_events")
    op.drop_index("uq_pattern_affected_endpoint", table_name="graph_edges")
    op.drop_column("approval_requests", "justification")
    op.drop_constraint("ck_positive_count", "failure_patterns")
    op.alter_column("failure_patterns", "graph_node_id", nullable=True)
    op.drop_constraint("failure_patterns_graph_node_id_fkey", "failure_patterns", type_="foreignkey")
    op.create_foreign_key("failure_patterns_graph_node_id_fkey", "failure_patterns", "graph_nodes",
                          ["graph_node_id"], ["id"], ondelete="SET NULL")
    for table, col, parent in LINKS:
        op.drop_constraint(f"fk_{table}_{col}_scope", table, type_="foreignkey")
    for table in ("graph_nodes", "failure_patterns", "apis", "request_events"):
        op.drop_constraint(f"uq_{table}_scope_id", table, type_="unique")
    for table in (*SCOPED, "failure_patterns", "api_spec_imports"):
        op.drop_constraint(f"fk_{table}_scope", table, type_="foreignkey")
        if table in SCOPED:
            for key in SCOPE:
                op.alter_column(table, key, nullable=True)
    op.drop_constraint("uq_environment_owner", "environments", type_="unique")
    op.alter_column("failure_patterns", "fingerprint", type_=sa.String(64))
