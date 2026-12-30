"""SCAP 2.0 intelligence data model, multi-tenancy, and failure patterns.

Revision ID: 0002_scap_v2_intelligence
Revises: 0001_initial_schema
Create Date: 2026-11-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_scap_v2_intelligence"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Default application and environment constants
DEFAULT_APP_ID = "00000000-0000-0000-0000-000000000001"
LEGACY_UNCLASSIFIED_ENV_ID = "00000000-0000-0000-0000-000000000002"
PROD_ENV_ID = "00000000-0000-0000-0000-000000000003"
STAGE_ENV_ID = "00000000-0000-0000-0000-000000000004"
DEV_ENV_ID = "00000000-0000-0000-0000-000000000005"


def upgrade() -> None:
    # ── 1. Create applications table ─────────────────────────────────────────
    op.create_table(
        "applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("slug", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index("ix_applications_name", "applications", ["name"])
    op.create_index("ix_applications_slug", "applications", ["slug"])

    # ── 2. Create environments table ────────────────────────────────────────
    op.create_table(
        "environments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("application_id", "name", name="uq_environments_app_name"),
    )
    op.create_index("ix_environments_application_id", "environments", ["application_id"])

    # ── 3. Seed Default Application and Environments ─────────────────────────
    op.execute(f"""
        INSERT INTO applications (id, name, slug, description, created_at, updated_at)
        VALUES ('{DEFAULT_APP_ID}', 'Default Application', 'default-application', 'System default application for SCAP deployment', now(), now())
        ON CONFLICT (id) DO NOTHING;
    """)

    op.execute(f"""
        INSERT INTO environments (id, application_id, name, is_default, created_at)
        VALUES 
            ('{LEGACY_UNCLASSIFIED_ENV_ID}', '{DEFAULT_APP_ID}', 'legacy_unclassified', false, now()),
            ('{PROD_ENV_ID}', '{DEFAULT_APP_ID}', 'production', true, now()),
            ('{STAGE_ENV_ID}', '{DEFAULT_APP_ID}', 'staging', false, now()),
            ('{DEV_ENV_ID}', '{DEFAULT_APP_ID}', 'development', false, now())
        ON CONFLICT (application_id, name) DO NOTHING;
    """)

    # ── 4. Create failure_patterns table ─────────────────────────────────────
    op.create_table(
        "failure_patterns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("environments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("api_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("apis.id", ondelete="SET NULL"), nullable=True),
        sa.Column("endpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("api_endpoints.id", ondelete="SET NULL"), nullable=True),
        sa.Column("graph_node_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("graph_nodes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("failure_class", sa.String(64), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("attributes", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("application_id", "environment_id", "fingerprint", name="uq_failure_patterns_app_env_fingerprint"),
        sa.UniqueConstraint("graph_node_id", name="uq_failure_patterns_graph_node_id"),
    )
    op.create_index("ix_failure_patterns_application_id", "failure_patterns", ["application_id"])
    op.create_index("ix_failure_patterns_environment_id", "failure_patterns", ["environment_id"])
    op.create_index("ix_failure_patterns_api_id", "failure_patterns", ["api_id"])
    op.create_index("ix_failure_patterns_endpoint_id", "failure_patterns", ["endpoint_id"])
    op.create_index("ix_failure_patterns_fingerprint", "failure_patterns", ["fingerprint"])
    op.create_index("ix_failure_patterns_failure_class", "failure_patterns", ["failure_class"])

    # ── 5. Create api_spec_imports table ─────────────────────────────────────
    op.create_table(
        "api_spec_imports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("environments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("spec_type", sa.String(32), nullable=False),
        sa.Column("spec_version", sa.String(32), nullable=False),
        sa.Column("filename", sa.String(256), nullable=False),
        sa.Column("raw_spec", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="COMPLETED"),
        sa.Column("warnings", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_api_spec_imports_application_id", "api_spec_imports", ["application_id"])
    op.create_index("ix_api_spec_imports_environment_id", "api_spec_imports", ["environment_id"])
    op.create_index("ix_api_spec_imports_checksum", "api_spec_imports", ["checksum"])

    # ── 6. Add columns to existing operational tables ────────────────────────
    # apis
    op.add_column("apis", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("apis", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_apis_application_id", "apis", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_apis_environment_id", "apis", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_apis_application_id", "apis", ["application_id"])
    op.create_index("ix_apis_environment_id", "apis", ["environment_id"])

    # graph_nodes
    op.add_column("graph_nodes", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("graph_nodes", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_graph_nodes_application_id", "graph_nodes", "applications", ["application_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_graph_nodes_environment_id", "graph_nodes", "environments", ["environment_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_graph_nodes_application_id", "graph_nodes", ["application_id"])
    op.create_index("ix_graph_nodes_environment_id", "graph_nodes", ["environment_id"])

    # graph_edges
    op.add_column("graph_edges", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("graph_edges", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("graph_edges", sa.Column("evidence_count", sa.Integer(), server_default="1", nullable=False))
    op.add_column("graph_edges", sa.Column("confidence", sa.Float(), server_default="1.0", nullable=False))
    op.add_column("graph_edges", sa.Column("verification_status", sa.String(32), server_default="UNVERIFIED", nullable=False))
    op.add_column("graph_edges", sa.Column("provenance", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.create_foreign_key("fk_graph_edges_application_id", "graph_edges", "applications", ["application_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_graph_edges_environment_id", "graph_edges", "environments", ["environment_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_graph_edges_application_id", "graph_edges", ["application_id"])
    op.create_index("ix_graph_edges_environment_id", "graph_edges", ["environment_id"])
    op.create_index("ix_graph_edges_verification_status", "graph_edges", ["verification_status"])

    # embedding_records
    op.add_column("embedding_records", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_embedding_records_application_id", "embedding_records", "applications", ["application_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_embedding_records_application_id", "embedding_records", ["application_id"])

    # request_events
    op.add_column("request_events", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("request_events", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_request_events_application_id", "request_events", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_request_events_environment_id", "request_events", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_request_events_application_id", "request_events", ["application_id"])
    op.create_index("ix_request_events_environment_id", "request_events", ["environment_id"])

    # failure_events
    op.add_column("failure_events", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("failure_events", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("failure_events", sa.Column("failure_pattern_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_failure_events_application_id", "failure_events", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_failure_events_environment_id", "failure_events", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_failure_events_failure_pattern_id", "failure_events", "failure_patterns", ["failure_pattern_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_failure_events_application_id", "failure_events", ["application_id"])
    op.create_index("ix_failure_events_environment_id", "failure_events", ["environment_id"])
    op.create_index("ix_failure_events_failure_pattern_id", "failure_events", ["failure_pattern_id"])

    # recovery_cases
    op.add_column("recovery_cases", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("recovery_cases", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("recovery_cases", sa.Column("failure_pattern_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_recovery_cases_application_id", "recovery_cases", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_recovery_cases_environment_id", "recovery_cases", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_recovery_cases_failure_pattern_id", "recovery_cases", "failure_patterns", ["failure_pattern_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_recovery_cases_application_id", "recovery_cases", ["application_id"])
    op.create_index("ix_recovery_cases_environment_id", "recovery_cases", ["environment_id"])
    op.create_index("ix_recovery_cases_failure_pattern_id", "recovery_cases", ["failure_pattern_id"])

    # recovery_attempts
    op.add_column("recovery_attempts", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("recovery_attempts", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_recovery_attempts_application_id", "recovery_attempts", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_recovery_attempts_environment_id", "recovery_attempts", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_recovery_attempts_application_id", "recovery_attempts", ["application_id"])
    op.create_index("ix_recovery_attempts_environment_id", "recovery_attempts", ["environment_id"])

    # correction_candidates
    op.add_column("correction_candidates", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_correction_candidates_application_id", "correction_candidates", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_correction_candidates_application_id", "correction_candidates", ["application_id"])

    # policies
    op.add_column("policies", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("policies", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_policies_application_id", "policies", "applications", ["application_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_policies_environment_id", "policies", "environments", ["environment_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_policies_application_id", "policies", ["application_id"])
    op.create_index("ix_policies_environment_id", "policies", ["environment_id"])

    # approval_requests
    op.add_column("approval_requests", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("approval_requests", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_approval_requests_application_id", "approval_requests", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_approval_requests_environment_id", "approval_requests", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_approval_requests_application_id", "approval_requests", ["application_id"])
    op.create_index("ix_approval_requests_environment_id", "approval_requests", ["environment_id"])

    # audit_events
    op.add_column("audit_events", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("audit_events", sa.Column("environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_audit_events_application_id", "audit_events", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_audit_events_environment_id", "audit_events", "environments", ["environment_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_audit_events_application_id", "audit_events", ["application_id"])
    op.create_index("ix_audit_events_environment_id", "audit_events", ["environment_id"])

    # model_runs
    op.add_column("model_runs", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_model_runs_application_id", "model_runs", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_model_runs_application_id", "model_runs", ["application_id"])

    # evaluation_runs
    op.add_column("evaluation_runs", sa.Column("application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_evaluation_runs_application_id", "evaluation_runs", "applications", ["application_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_evaluation_runs_application_id", "evaluation_runs", ["application_id"])

    # users
    op.add_column("users", sa.Column("default_application_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("users", sa.Column("default_environment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_users_default_application_id", "users", "applications", ["default_application_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_users_default_environment_id", "users", "environments", ["default_environment_id"], ["id"], ondelete="SET NULL")

    # ── 7. Backfill existing records to legacy_unclassified ──────────────────
    tables_to_backfill_app_env = [
        "apis", "graph_nodes", "request_events", "failure_events",
        "recovery_cases", "recovery_attempts", "policies",
        "approval_requests", "audit_events"
    ]
    for tbl in tables_to_backfill_app_env:
        op.execute(f"""
            UPDATE {tbl} 
            SET application_id = '{DEFAULT_APP_ID}'
            WHERE application_id IS NULL;
        """)
        op.execute(f"""
            UPDATE {tbl} 
            SET environment_id = '{LEGACY_UNCLASSIFIED_ENV_ID}'
            WHERE environment_id IS NULL;
        """)

    # Backfill graph_edges application_id & environment_id from source node
    op.execute(f"""
        UPDATE graph_edges ge
        SET application_id = gn.application_id,
            environment_id = gn.environment_id
        FROM graph_nodes gn
        WHERE ge.source_node_id = gn.id
          AND (ge.application_id IS NULL OR ge.environment_id IS NULL);
    """)
    op.execute(f"""
        UPDATE graph_edges
        SET application_id = '{DEFAULT_APP_ID}',
            environment_id = '{LEGACY_UNCLASSIFIED_ENV_ID}'
        WHERE application_id IS NULL OR environment_id IS NULL;
    """)

    # Backfill embedding_records from graph_nodes
    op.execute(f"""
        UPDATE embedding_records er
        SET application_id = gn.application_id
        FROM graph_nodes gn
        WHERE er.graph_node_id = gn.id
          AND er.application_id IS NULL;
    """)
    op.execute(f"""
        UPDATE embedding_records
        SET application_id = '{DEFAULT_APP_ID}'
        WHERE application_id IS NULL;
    """)

    # Backfill app-only tables
    for tbl in ["correction_candidates", "model_runs", "evaluation_runs"]:
        op.execute(f"""
            UPDATE {tbl}
            SET application_id = '{DEFAULT_APP_ID}'
            WHERE application_id IS NULL;
        """)

    # ── 8. Enforce scoped unique constraints on graph nodes and edges ─────────
    # Drop legacy unique constraints if present and replace with app/env scoped constraints
    op.execute("ALTER TABLE graph_nodes DROP CONSTRAINT IF EXISTS uq_graph_node_type_external_id;")
    op.create_unique_constraint(
        "uq_graph_node_app_env_type_ext",
        "graph_nodes",
        ["application_id", "environment_id", "node_type", "external_id"],
    )

    op.execute("ALTER TABLE graph_edges DROP CONSTRAINT IF EXISTS uq_graph_edge_src_tgt_type;")
    op.create_unique_constraint(
        "uq_graph_edge_app_env_src_tgt_type",
        "graph_edges",
        ["application_id", "environment_id", "source_node_id", "target_node_id", "edge_type"],
    )

    op.execute("ALTER TABLE policies DROP CONSTRAINT IF EXISTS policies_action_type_key;")
    op.create_unique_constraint(
        "uq_policies_app_env_action",
        "policies",
        ["application_id", "environment_id", "action_type"],
    )

    # ── 9. Graph edge isolation trigger ──────────────────────────────────────
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_enforce_graph_edge_isolation()
        RETURNS TRIGGER AS $$
        DECLARE
            src_app_id UUID;
            tgt_app_id UUID;
            src_env_id UUID;
            tgt_env_id UUID;
        BEGIN
            SELECT application_id, environment_id INTO src_app_id, src_env_id 
            FROM graph_nodes WHERE id = NEW.source_node_id;

            SELECT application_id, environment_id INTO tgt_app_id, tgt_env_id 
            FROM graph_nodes WHERE id = NEW.target_node_id;

            IF src_app_id IS DISTINCT FROM tgt_app_id THEN
                RAISE EXCEPTION 'Cross-application graph edges are prohibited: source app (%) != target app (%)',
                    src_app_id, tgt_app_id;
            END IF;

            IF src_env_id IS DISTINCT FROM tgt_env_id THEN
                RAISE EXCEPTION 'Cross-environment graph edges are prohibited: source env (%) != target env (%)',
                    src_env_id, tgt_env_id;
            END IF;

            NEW.application_id := src_app_id;
            NEW.environment_id := src_env_id;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)

    op.execute("DROP TRIGGER IF EXISTS check_graph_edge_isolation ON graph_edges;")

    op.execute("""
        CREATE TRIGGER check_graph_edge_isolation
        BEFORE INSERT OR UPDATE ON graph_edges
        FOR EACH ROW
        EXECUTE FUNCTION trg_enforce_graph_edge_isolation();
    """)


def downgrade() -> None:
    # ── 1. Drop trigger and function ─────────────────────────────────────────
    op.execute("DROP TRIGGER IF EXISTS check_graph_edge_isolation ON graph_edges;")
    op.execute("DROP FUNCTION IF EXISTS trg_enforce_graph_edge_isolation();")

    # ── 2. Restore original unique constraints ───────────────────────────────
    op.drop_constraint("uq_policies_app_env_action", "policies", type_="unique")
    op.create_unique_constraint("policies_action_type_key", "policies", ["action_type"])

    op.drop_constraint("uq_graph_edge_app_env_src_tgt_type", "graph_edges", type_="unique")
    op.create_unique_constraint("uq_graph_edge_src_tgt_type", "graph_edges", ["source_node_id", "target_node_id", "edge_type"])

    op.drop_constraint("uq_graph_node_app_env_type_ext", "graph_nodes", type_="unique")
    op.create_unique_constraint("uq_graph_node_type_external_id", "graph_nodes", ["node_type", "external_id"])

    # ── 3. Drop foreign keys and columns from existing tables ────────────────
    # users
    op.drop_constraint("fk_users_default_environment_id", "users", type_="foreignkey")
    op.drop_constraint("fk_users_default_application_id", "users", type_="foreignkey")
    op.drop_column("users", "default_environment_id")
    op.drop_column("users", "default_application_id")

    # evaluation_runs
    op.drop_index("ix_evaluation_runs_application_id", "evaluation_runs")
    op.drop_constraint("fk_evaluation_runs_application_id", "evaluation_runs", type_="foreignkey")
    op.drop_column("evaluation_runs", "application_id")

    # model_runs
    op.drop_index("ix_model_runs_application_id", "model_runs")
    op.drop_constraint("fk_model_runs_application_id", "model_runs", type_="foreignkey")
    op.drop_column("model_runs", "application_id")

    # audit_events
    op.drop_index("ix_audit_events_environment_id", "audit_events")
    op.drop_index("ix_audit_events_application_id", "audit_events")
    op.drop_constraint("fk_audit_events_environment_id", "audit_events", type_="foreignkey")
    op.drop_constraint("fk_audit_events_application_id", "audit_events", type_="foreignkey")
    op.drop_column("audit_events", "environment_id")
    op.drop_column("audit_events", "application_id")

    # approval_requests
    op.drop_index("ix_approval_requests_environment_id", "approval_requests")
    op.drop_index("ix_approval_requests_application_id", "approval_requests")
    op.drop_constraint("fk_approval_requests_environment_id", "approval_requests", type_="foreignkey")
    op.drop_constraint("fk_approval_requests_application_id", "approval_requests", type_="foreignkey")
    op.drop_column("approval_requests", "environment_id")
    op.drop_column("approval_requests", "application_id")

    # policies
    op.drop_index("ix_policies_environment_id", "policies")
    op.drop_index("ix_policies_application_id", "policies")
    op.drop_constraint("fk_policies_environment_id", "policies", type_="foreignkey")
    op.drop_constraint("fk_policies_application_id", "policies", type_="foreignkey")
    op.drop_column("policies", "environment_id")
    op.drop_column("policies", "application_id")

    # correction_candidates
    op.drop_index("ix_correction_candidates_application_id", "correction_candidates")
    op.drop_constraint("fk_correction_candidates_application_id", "correction_candidates", type_="foreignkey")
    op.drop_column("correction_candidates", "application_id")

    # recovery_attempts
    op.drop_index("ix_recovery_attempts_environment_id", "recovery_attempts")
    op.drop_index("ix_recovery_attempts_application_id", "recovery_attempts")
    op.drop_constraint("fk_recovery_attempts_environment_id", "recovery_attempts", type_="foreignkey")
    op.drop_constraint("fk_recovery_attempts_application_id", "recovery_attempts", type_="foreignkey")
    op.drop_column("recovery_attempts", "environment_id")
    op.drop_column("recovery_attempts", "application_id")

    # recovery_cases
    op.drop_index("ix_recovery_cases_failure_pattern_id", "recovery_cases")
    op.drop_index("ix_recovery_cases_environment_id", "recovery_cases")
    op.drop_index("ix_recovery_cases_application_id", "recovery_cases")
    op.drop_constraint("fk_recovery_cases_failure_pattern_id", "recovery_cases", type_="foreignkey")
    op.drop_constraint("fk_recovery_cases_environment_id", "recovery_cases", type_="foreignkey")
    op.drop_constraint("fk_recovery_cases_application_id", "recovery_cases", type_="foreignkey")
    op.drop_column("recovery_cases", "failure_pattern_id")
    op.drop_column("recovery_cases", "environment_id")
    op.drop_column("recovery_cases", "application_id")

    # failure_events
    op.drop_index("ix_failure_events_failure_pattern_id", "failure_events")
    op.drop_index("ix_failure_events_environment_id", "failure_events")
    op.drop_index("ix_failure_events_application_id", "failure_events")
    op.drop_constraint("fk_failure_events_failure_pattern_id", "failure_events", type_="foreignkey")
    op.drop_constraint("fk_failure_events_environment_id", "failure_events", type_="foreignkey")
    op.drop_constraint("fk_failure_events_application_id", "failure_events", type_="foreignkey")
    op.drop_column("failure_events", "failure_pattern_id")
    op.drop_column("failure_events", "environment_id")
    op.drop_column("failure_events", "application_id")

    # request_events
    op.drop_index("ix_request_events_environment_id", "request_events")
    op.drop_index("ix_request_events_application_id", "request_events")
    op.drop_constraint("fk_request_events_environment_id", "request_events", type_="foreignkey")
    op.drop_constraint("fk_request_events_application_id", "request_events", type_="foreignkey")
    op.drop_column("request_events", "environment_id")
    op.drop_column("request_events", "application_id")

    # embedding_records
    op.drop_index("ix_embedding_records_application_id", "embedding_records")
    op.drop_constraint("fk_embedding_records_application_id", "embedding_records", type_="foreignkey")
    op.drop_column("embedding_records", "application_id")

    # graph_edges
    op.drop_index("ix_graph_edges_verification_status", "graph_edges")
    op.drop_index("ix_graph_edges_environment_id", "graph_edges")
    op.drop_index("ix_graph_edges_application_id", "graph_edges")
    op.drop_constraint("fk_graph_edges_environment_id", "graph_edges", type_="foreignkey")
    op.drop_constraint("fk_graph_edges_application_id", "graph_edges", type_="foreignkey")
    op.drop_column("graph_edges", "provenance")
    op.drop_column("graph_edges", "verification_status")
    op.drop_column("graph_edges", "confidence")
    op.drop_column("graph_edges", "evidence_count")
    op.drop_column("graph_edges", "environment_id")
    op.drop_column("graph_edges", "application_id")

    # graph_nodes
    op.drop_index("ix_graph_nodes_environment_id", "graph_nodes")
    op.drop_index("ix_graph_nodes_application_id", "graph_nodes")
    op.drop_constraint("fk_graph_nodes_environment_id", "graph_nodes", type_="foreignkey")
    op.drop_constraint("fk_graph_nodes_application_id", "graph_nodes", type_="foreignkey")
    op.drop_column("graph_nodes", "environment_id")
    op.drop_column("graph_nodes", "application_id")

    # apis
    op.drop_index("ix_apis_environment_id", "apis")
    op.drop_index("ix_apis_application_id", "apis")
    op.drop_constraint("fk_apis_environment_id", "apis", type_="foreignkey")
    op.drop_constraint("fk_apis_application_id", "apis", type_="foreignkey")
    op.drop_column("apis", "environment_id")
    op.drop_column("apis", "application_id")

    # ── 4. Drop new tables ───────────────────────────────────────────────────
    op.drop_table("api_spec_imports")
    op.drop_table("failure_patterns")
    op.drop_table("environments")
    op.drop_table("applications")
