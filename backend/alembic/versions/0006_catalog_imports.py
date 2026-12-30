"""Permit scoped catalog registration and append-only import history."""
from alembic import op
import sqlalchemy as sa

revision = "0006_catalog_imports"
down_revision = "0005_scope_isolation"
CHILDREN = ("api_versions", "api_parameters")


def runtime_role():
    return op.get_bind().scalar(sa.text("SELECT 'scap_runtime_' || md5(current_database())"))


def upgrade():
    role = runtime_role()
    op.add_column("api_endpoints", sa.Column("match_path", sa.Text(), nullable=True))
    op.execute(f"GRANT INSERT ON api_endpoints, api_spec_imports TO {role}")
    for table in CHILDREN:
        # api_endpoints is itself filtered through the owning scoped API.
        rule = f"EXISTS (SELECT FROM api_endpoints ep WHERE ep.id={table}.endpoint_id)"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scoped_access ON {table} USING ({rule}) WITH CHECK ({rule})")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO {role}")


def downgrade():
    role = runtime_role()
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT FROM api_endpoints WHERE match_path IS NOT NULL)")):
        raise RuntimeError("Cannot discard imported endpoint mappings. Restore a verified backup.")
    for table in CHILDREN:
        op.execute(f"REVOKE SELECT, INSERT ON {table} FROM {role}")
        op.execute(f"DROP POLICY scoped_access ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE INSERT ON api_endpoints, api_spec_imports FROM {role}")
    op.drop_column("api_endpoints", "match_path")
