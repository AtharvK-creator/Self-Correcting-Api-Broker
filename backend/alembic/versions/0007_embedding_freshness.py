"""Track structural revisions and comparable vector spaces without rewriting old vectors."""
from alembic import op
import sqlalchemy as sa

revision = "0007_embedding_freshness"
down_revision = "0006_catalog_imports"


def upgrade():
    op.execute("ALTER TABLE graph_nodes ADD COLUMN embedding_revision bigint NOT NULL DEFAULT 0")
    # Existing vectors have no trustworthy generation identity. Retain them as stale.
    op.execute("""ALTER TABLE embedding_records ADD COLUMN source_revision bigint,
                ADD COLUMN generated_at timestamptz, ADD COLUMN space_id uuid""")
    op.execute("""ALTER TABLE embedding_records ALTER COLUMN generated_at SET DEFAULT clock_timestamp()""")
    op.execute("""
        CREATE FUNCTION scap_touch_embeddings() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE affected uuid[];
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                affected := ARRAY[OLD.source_node_id, OLD.target_node_id];
            END IF;
            IF TG_OP <> 'DELETE' THEN
                affected := affected || ARRAY[NEW.source_node_id, NEW.target_node_id];
            END IF;
            PERFORM id FROM graph_nodes WHERE id = ANY(affected) ORDER BY id FOR NO KEY UPDATE;
            UPDATE graph_nodes SET embedding_revision = embedding_revision + 1 WHERE id = ANY(affected);
            RETURN NULL;
        END $$""")
    # Evidence counts change on every observation. Only invalidate actual training inputs.
    op.execute("""CREATE TRIGGER scap_edge_changed AFTER INSERT OR DELETE OR UPDATE OF
        source_node_id, target_node_id, edge_type, weight, verification_status ON graph_edges
        FOR EACH ROW EXECUTE FUNCTION scap_touch_embeddings()""")
    op.execute("""CREATE VIEW scap_embedding_status WITH (security_invoker=true) AS
        SELECT n.application_id, n.environment_id, n.id AS graph_node_id, n.embedding_revision,
               e.model_name, e.model_version, e.dimension, e.generated_at, e.space_id,
               (e.space_id IS NULL OR e.source_revision IS DISTINCT FROM n.embedding_revision
                OR e.embedding IS NULL OR e.dimension <> 128 OR e.generated_at IS NULL
                OR e.generated_at < now() - interval '24 hours') AS is_stale
        FROM graph_nodes n LEFT JOIN embedding_records e ON e.graph_node_id=n.id
            AND e.application_id=n.application_id AND e.model_name='node2vec' AND e.model_version='v1.0'""")
    role = op.get_bind().scalar(sa.text("SELECT 'scap_runtime_' || md5(current_database())"))
    op.execute(f"GRANT SELECT ON scap_embedding_status TO {role}")


def downgrade():
    op.execute("DROP VIEW scap_embedding_status")
    op.execute("DROP TRIGGER scap_edge_changed ON graph_edges")
    op.execute("DROP FUNCTION scap_touch_embeddings()")
    op.execute("ALTER TABLE embedding_records DROP COLUMN source_revision, DROP COLUMN generated_at, DROP COLUMN space_id")
    op.execute("ALTER TABLE graph_nodes DROP COLUMN embedding_revision")
