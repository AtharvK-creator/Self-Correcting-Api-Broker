"""Scope grants, local uniqueness and a non-owner RLS role for HTTP transactions."""
import sqlalchemy as sa
from alembic import op

revision = "0005_scope_isolation"
down_revision = "0004_graph_lifecycle"

PAIR = ["application_id", "environment_id"]
NEW = ("correction_candidates", "model_runs", "evaluation_runs")
DIRECT = (*NEW, "apis", "graph_nodes", "graph_edges", "failure_patterns", "request_events",
          "failure_events", "recovery_cases", "recovery_attempts", "approval_requests",
          "audit_events", "policies", "api_spec_imports")
INDIRECT = {
    "embedding_records": """EXISTS (SELECT FROM graph_nodes n WHERE n.id=graph_node_id
                            AND n.application_id=embedding_records.application_id)""",
    "api_endpoints": "EXISTS (SELECT FROM apis a WHERE a.id=api_id)",
}
UNIQUE = (("apis", "name", "uq_api_scope_name"),
          ("recovery_attempts", "correlation_id", "uq_attempt_scope_corr"))
LINKS = (
    ("recovery_attempts", "original_request_event_id", "request_events"),
    ("recovery_attempts", "corrected_request_event_id", "request_events"),
    ("recovery_attempts", "failure_event_id", "failure_events"),
    ("recovery_attempts", "selected_candidate_id", "correction_candidates"),
    ("recovery_attempts", "recovery_case_id", "recovery_cases"),
    ("correction_candidates", "recovery_case_id", "recovery_cases"),
    ("approval_requests", "candidate_id", "correction_candidates"),
    ("recovery_cases", "api_id", "apis"),
)
PARENTS = ("failure_events", "correction_candidates", "recovery_cases")


def role_name():
    return op.get_bind().scalar(sa.text("SELECT 'scap_runtime_' || md5(current_database())"))


def upgrade():
    op.create_table("user_scopes",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("application_id", sa.Uuid(), primary_key=True),
        sa.Column("environment_id", sa.Uuid(), primary_key=True),
        sa.ForeignKeyConstraint(PAIR, ["environments.application_id", "environments.id"], ondelete="CASCADE"))
    op.create_foreign_key("fk_user_default_scope", "users", "environments",
                          ["default_application_id", "default_environment_id"], ["application_id", "id"])
    for table in NEW:
        op.add_column(table, sa.Column("environment_id", sa.Uuid(), sa.ForeignKey("environments.id")))
        # Only infer ownership from a unique existing attempt. Unknown records stay private.
        if table != "evaluation_runs":
            op.execute(f"""UPDATE {table} c SET environment_id=a.environment_id
                           FROM recovery_attempts a WHERE a.correlation_id=c.correlation_id
                           AND a.application_id=c.application_id""")
        op.create_foreign_key(f"fk_{table}_scope", table, "environments", PAIR, ["application_id", "id"])
    for table, col, name in UNIQUE:
        op.create_unique_constraint(name, table, PAIR + [col])
        op.drop_constraint(f"{table}_{col}_key", table, type_="unique")
    for table in PARENTS:
        op.create_unique_constraint(f"uq_{table}_scope_id", table, PAIR + ["id"])
    for table, col, parent in LINKS:
        op.create_foreign_key(f"fk_{table}_{col}_scope", table, parent, PAIR + [col], PAIR + ["id"])
    op.create_unique_constraint("uq_graph_node_app_id", "graph_nodes", ["application_id", "id"])
    op.execute("""UPDATE embedding_records e SET application_id=n.application_id FROM graph_nodes n
                  WHERE e.graph_node_id=n.id AND e.application_id IS NULL""")
    op.alter_column("embedding_records", "application_id", nullable=False)
    op.create_foreign_key("fk_embedding_owner", "embedding_records", "graph_nodes",
                          ["application_id", "graph_node_id"], ["application_id", "id"])

    # Never adopt a pre-existing role with unknown privileges.
    role = role_name()
    op.execute(f"CREATE ROLE {role} NOLOGIN NOBYPASSRLS")
    op.execute(f"GRANT {role} TO CURRENT_USER WITH INHERIT FALSE")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    op.execute(f"GRANT SELECT ON environments TO {role}")
    predicate = """application_id = NULLIF(current_setting('scap.current_app_id', true), '')::uuid
               AND environment_id = NULLIF(current_setting('scap.current_env_id', true), '')::uuid"""
    for table in (*DIRECT, *INDIRECT):
        rule = INDIRECT.get(table, predicate)
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_access ON {table} USING ({rule}) WITH CHECK ({rule})")
        rights = "SELECT, INSERT, UPDATE"
        if table in ("api_endpoints", "embedding_records", "api_spec_imports"):
            rights = "SELECT"
        if table in ("audit_events", "model_runs"):
            rights = "SELECT, INSERT"
        op.execute(f"GRANT {rights} ON {table} TO {role}")


def downgrade():
    for table in NEW:
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS(SELECT FROM {table} WHERE environment_id IS NOT NULL)")):
            raise RuntimeError("Cannot discard environment ownership. Restore a verified snapshot.")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM user_scopes)")):
        raise RuntimeError("Cannot discard access grants")
    role = role_name()
    for table in (*DIRECT, *INDIRECT):
        op.execute(f"DROP POLICY scoped_access ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM {role}")
    op.execute(f"REVOKE SELECT ON environments FROM {role}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")
    op.execute(f"DROP ROLE {role}")
    op.drop_constraint("fk_embedding_owner", "embedding_records")
    op.alter_column("embedding_records", "application_id", nullable=True)
    op.drop_constraint("uq_graph_node_app_id", "graph_nodes")
    for table, col, parent in LINKS:
        op.drop_constraint(f"fk_{table}_{col}_scope", table)
    for table in PARENTS:
        op.drop_constraint(f"uq_{table}_scope_id", table)
    for table, col, name in UNIQUE:
        op.create_unique_constraint(f"{table}_{col}_key", table, [col])
        op.drop_constraint(name, table)
    for table in NEW:
        op.drop_constraint(f"fk_{table}_scope", table)
        op.drop_column(table, "environment_id")
    op.drop_constraint("fk_user_default_scope", "users")
    op.drop_table("user_scopes")
