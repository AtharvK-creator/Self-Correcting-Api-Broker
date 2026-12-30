"""Graph scope and audited failure pattern lineage."""
import sqlalchemy as sa
from alembic import op

revision = "0004_graph_lifecycle"
down_revision = "0003_pattern_integrity"


def upgrade():
    op.create_index("uq_merge_source", "graph_edges", ["source_node_id"], unique=True,
                    postgresql_where=sa.text("edge_type='MERGED_INTO'"))
    op.create_index("uq_split_child", "graph_edges", ["source_node_id"], unique=True,
                    postgresql_where=sa.text("edge_type='SPLIT_FROM'"))
    # PostgreSQL runs same-kind triggers alphabetically. Check explicit ownership
    # before 0002 derives edge ownership from the source. Keep its trigger intact.
    op.execute("""
        CREATE FUNCTION scap_check_lineage() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            s graph_nodes%ROWTYPE;
            t graph_nodes%ROWTYPE;
            a failure_patterns%ROWTYPE;
            b failure_patterns%ROWTYPE;
        BEGIN
            IF TG_OP <> 'INSERT' AND OLD.edge_type IN ('MERGED_INTO','SPLIT_FROM') THEN
                RAISE EXCEPTION 'Pattern lineage is immutable' USING ERRCODE='23514';
            END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            SELECT * INTO s FROM graph_nodes WHERE id=NEW.source_node_id;
            SELECT * INTO t FROM graph_nodes WHERE id=NEW.target_node_id;
            IF s.id IS NULL OR t.id IS NULL OR
               (s.application_id,s.environment_id) IS DISTINCT FROM (t.application_id,t.environment_id)
               OR (NEW.application_id IS NOT NULL AND NEW.application_id<>s.application_id)
               OR (NEW.environment_id IS NOT NULL AND NEW.environment_id<>s.environment_id) THEN
                RAISE EXCEPTION 'Invalid graph endpoint or scope' USING ERRCODE='23503';
            END IF;
            IF NEW.edge_type IN ('MERGED_INTO','SPLIT_FROM') THEN
                SELECT * INTO a FROM failure_patterns WHERE graph_node_id=s.id;
                SELECT * INTO b FROM failure_patterns WHERE graph_node_id=t.id;
                IF a.id IS NULL OR b.id IS NULL OR a.id=b.id OR a.api_id IS NULL OR
                   s.node_type <> 'FAILURE_PATTERN' OR t.node_type <> 'FAILURE_PATTERN' OR
                   (a.api_id,a.endpoint_id,a.attributes->>'path',a.attributes->>'method',
                    a.failure_class,a.http_status) IS DISTINCT FROM
                   (b.api_id,b.endpoint_id,b.attributes->>'path',b.attributes->>'method',
                    b.failure_class,b.http_status) OR b.status <> 'ACTIVE' OR
                   (NEW.edge_type='MERGED_INTO' AND a.status <> 'MERGED') OR
                   (NEW.edge_type='SPLIT_FROM' AND
                       b.attributes->>'split_fingerprint' IS DISTINCT FROM a.fingerprint) THEN
                    RAISE EXCEPTION 'Invalid pattern lineage' USING ERRCODE='23514';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM audit_events ev
                    WHERE ev.id=(NEW.provenance->>'audit_id')::uuid AND ev.actor_id IS NOT NULL
                      AND ev.application_id=s.application_id AND ev.environment_id=s.environment_id
                      AND ((NEW.edge_type='MERGED_INTO' AND ev.event_type='PATTERN_MERGED'
                            AND ev.detail->>'source_id'=a.id::text AND ev.detail->>'target_id'=b.id::text)
                        OR (NEW.edge_type='SPLIT_FROM' AND ev.event_type='PATTERN_SPLIT'
                            AND ev.detail->>'source_id'=b.id::text AND ev.detail->>'new_fingerprint'=a.fingerprint))
                ) THEN
                    RAISE EXCEPTION 'Missing scoped operator evidence' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER aa_check_lineage BEFORE INSERT OR UPDATE OR DELETE ON graph_edges
        FOR EACH ROW EXECUTE FUNCTION scap_check_lineage()
    """)
    op.execute("""
        CREATE FUNCTION scap_check_merged_status() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- A pattern may be inserted and merged in the same transaction.
            -- Check its final state, not the queued INSERT image.
            IF EXISTS (
                SELECT 1 FROM failure_patterns p WHERE p.id=NEW.id
                AND (p.status='MERGED') IS DISTINCT FROM EXISTS (
                    SELECT 1 FROM graph_edges WHERE source_node_id=p.graph_node_id
                    AND edge_type='MERGED_INTO'
                )
            ) THEN
                RAISE EXCEPTION 'Merged pattern must have one outgoing merge' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER check_merged_status
        AFTER INSERT OR UPDATE OF status, graph_node_id ON failure_patterns
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION scap_check_merged_status()
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("""
        SELECT EXISTS(SELECT FROM graph_edges WHERE edge_type IN ('SPLIT_FROM','MERGED_INTO'))
        OR EXISTS(SELECT FROM failure_patterns WHERE attributes ? 'split_fingerprint')
    """)):
        raise RuntimeError("Resolve or restore pattern lineage before downgrading")
    op.execute("DROP TRIGGER check_merged_status ON failure_patterns")
    op.execute("DROP FUNCTION scap_check_merged_status()")
    op.execute("DROP TRIGGER aa_check_lineage ON graph_edges")
    op.execute("DROP FUNCTION scap_check_lineage()")
    op.drop_index("uq_split_child", table_name="graph_edges")
    op.drop_index("uq_merge_source", table_name="graph_edges")
