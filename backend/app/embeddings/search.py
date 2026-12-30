"""
pgvector similarity search — FEAT-014.

Uses cosine similarity via pgvector's <=> operator.
Authoritative vector store: PostgreSQL + pgvector (FINAL_DECISIONS #13).

NFR-004: Secrets never enter embeddings or search queries.
TAD §17: similarity search feeds recovery candidate generation.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy import text
from app.failures.patterns import DEFAULT_SCOPE
from sqlalchemy.ext.asyncio import AsyncSession

from app.embeddings.pipeline import EMBEDDING_DIM
from app.models.graph import EmbeddingRecord, GraphNode

logger = structlog.get_logger(__name__)


class VectorSearchResult:
    def __init__(
        self,
        *,
        node_id: uuid.UUID,
        node_type: str,
        label: str,
        external_id: str,
        cosine_similarity: float,
        attributes: dict,
    ):
        self.node_id = node_id
        self.node_type = node_type
        self.label = label
        self.external_id = external_id
        self.cosine_similarity = cosine_similarity
        self.attributes = attributes

    def __repr__(self) -> str:
        return (
            f"<VectorSearchResult node_id={self.node_id} "
            f"type={self.node_type} sim={self.cosine_similarity:.4f}>"
        )


class SimilaritySearchService:
    """
    Cosine-similarity search over node embeddings stored in pgvector.

    This class requires a real PostgreSQL connection with the pgvector
    extension installed. It will not work with SQLite.
    """

    def __init__(self, db: AsyncSession, scope=None):
        self.scope = scope or DEFAULT_SCOPE
        self.db = db

    async def search_by_vector(self, query_vector, *, node_type=None, limit=10, min_similarity=0.70,
                               space_id=uuid.UUID(int=0)):
        import math
        if (len(query_vector) != EMBEDDING_DIM or not all(math.isfinite(v) for v in query_vector)
                or not any(query_vector)):
            raise ValueError("Expected a finite nonzero 128-dimensional vector")
        return await self._nearest(node_type, limit, min_similarity, vector=str([float(v) for v in query_vector]),
                                   space_id=space_id)

    async def search_by_node_id(self, node_id, *, node_type=None, limit=10, min_similarity=0.70):
        return await self._nearest(node_type, limit, min_similarity, node_id=node_id)

    async def _nearest(self, node_type, limit, min_similarity, *, vector=None, space_id=None, node_id=None):
        if not 1 <= limit <= 100 or not -1 <= min_similarity <= 1:
            raise ValueError("Invalid similarity search bounds")
        # Keep the deterministic broker working during a rolling upgrade from 0006.
        if not await self.db.scalar(text("SELECT to_regclass('public.scap_embedding_status') IS NOT NULL")):
            return []
        # One snapshot prevents the query vector changing generations between reads.
        origin = ("SELECT embedding, space_id FROM fresh WHERE node_id=:node_id" if node_id else
                  "SELECT CAST(:vector AS vector) AS embedding, CAST(:space_id AS uuid) AS space_id")
        sql = text(f"""
            WITH fresh AS NOT MATERIALIZED (
                SELECT n.id AS node_id, n.node_type, n.label, n.external_id, n.attributes,
                       e.embedding, e.space_id
                FROM graph_nodes n JOIN embedding_records e
                  ON e.graph_node_id=n.id AND e.application_id=n.application_id
                WHERE n.application_id=:application_id AND n.environment_id=:environment_id
                  AND e.model_name='node2vec' AND e.model_version='v1.0' AND e.dimension=128
                  AND e.space_id IS NOT NULL AND e.source_revision=n.embedding_revision
                  AND e.generated_at >= now() - interval '24 hours' AND e.embedding IS NOT NULL
                  AND (n.node_type <> 'FAILURE_PATTERN' OR EXISTS (
                    SELECT FROM failure_patterns p WHERE p.graph_node_id=n.id AND p.status='ACTIVE'
                      AND p.application_id=n.application_id AND p.environment_id=n.environment_id))
                  AND (n.node_type <> 'RECOVERY_CASE' OR EXISTS (
                    SELECT FROM recovery_cases c WHERE c.graph_node_id=n.id
                      AND c.application_id=n.application_id AND c.environment_id=n.environment_id
                      AND c.maturity IN ('VALIDATED','ESTABLISHED')))
            ), origin AS ({origin})
            SELECT f.node_id, f.node_type, f.label, f.external_id, f.attributes,
                   1 - (f.embedding <=> o.embedding) AS cosine_similarity
            FROM fresh f JOIN origin o ON f.space_id=o.space_id
            WHERE f.node_id IS DISTINCT FROM CAST(:node_id AS uuid)
              AND (CAST(:kind AS text) IS NULL OR f.node_type=:kind)
              AND (f.embedding <=> o.embedding) <= :distance
            ORDER BY cosine_similarity DESC, f.node_id LIMIT :limit
        """)
        rows = await self.db.execute(sql, {**self.scope, "node_id": node_id, "vector": vector,
                                         "space_id": space_id, "kind": node_type,
                                         "distance": 1.0-min_similarity, "limit": limit})
        return [VectorSearchResult(**dict(row._mapping)) for row in rows]

    async def find_similar_contexts(
        self,
        context_node_id: uuid.UUID,
        *,
        limit: int = 5,
        min_similarity: float = 0.75,
    ) -> list[VectorSearchResult]:
        """
        Find similar REQUEST_CONTEXT nodes.

        Primary retrieval path for the recovery pipeline after embeddings
        have been computed by the Node2Vec pipeline.
        """
        return await self.search_by_node_id(
            context_node_id,
            node_type="REQUEST_CONTEXT",
            limit=limit,
            min_similarity=min_similarity,
        )

    async def ensure_ivfflat_index(self) -> None:
        """
        Create IVFFlat index on the embedding_records table if it doesn't exist.

        This is idempotent. Should be called once after sufficient data is loaded.
        pgvector recommends IVFFlat with lists = rows/1000, at least 10.
        """
        await self.db.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_embedding_records_vector_cosine
            ON embedding_records
            USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
        """))
        await self.db.flush()
        logger.info("ivfflat_index_ensured")
