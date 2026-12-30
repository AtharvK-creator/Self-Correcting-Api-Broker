"""
Node2Vec embedding pipeline — FEAT-012, FEAT-013.

Architecture (TAD §16, FINAL_DECISIONS #12, #13):
- NetworkX DiGraph built from PostgreSQL graph nodes/edges
- node2vec generates 128-dim embeddings
- Embeddings stored in PostgreSQL via pgvector (EmbeddingRecord table)
- This module runs INSIDE the Docker container (Python 3.11 + gcc)
  where numpy/scikit-learn build correctly.

NFR-004: Secrets never enter embeddings.
FINAL_DECISIONS #12: NetworkX is in-process/analytical only.
FINAL_DECISIONS #13: pgvector is the authoritative vector store.
"""

from __future__ import annotations

import asyncio
import uuid

import networkx as nx
import numpy as np
import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.failures.patterns import DEFAULT_SCOPE
from app.models.graph import GraphEdge, GraphNode

logger = structlog.get_logger(__name__)

# Embedding dimensionality (locked: TAD §16)
EMBEDDING_DIM = 128

# node2vec hyperparameters (configurable in future via settings)
_N2V_WALK_LENGTH = 30
_N2V_NUM_WALKS = 200
_N2V_P = 1.0   # return parameter
_N2V_Q = 1.0   # in-out parameter
_N2V_WINDOW = 10
_N2V_WORKERS = 1  # deterministic single-thread

EMBEDDING_STRATEGY = "node2vec"


def _build_networkx_graph(nodes: list[GraphNode], edges: list[GraphEdge]) -> nx.DiGraph:
    """
    Build a NetworkX DiGraph from ORM node/edge lists.

    Attributes are structural metadata only — no secret values
    ever reach this layer (enforced by context builder).
    """
    G = nx.DiGraph()
    for node in nodes:
        G.add_node(
            str(node.id),
            node_type=node.node_type,
        )
    for edge in edges:
        G.add_edge(
            str(edge.source_node_id),
            str(edge.target_node_id),
            edge_type=edge.edge_type,
            weight=float(edge.weight or 1.0),
        )
    return G


def _run_node2vec(G: nx.DiGraph) -> dict[str, np.ndarray]:
    """
    Run node2vec on a NetworkX graph.

    Returns a mapping of node_id (str) → 128-dim embedding vector.
    Isolated nodes have no structural evidence.
    """
    from node2vec import Node2Vec

    if G.number_of_edges() == 0:
        return {}

    G_undirected = G.to_undirected()

    n2v = Node2Vec(
        G_undirected,
        dimensions=EMBEDDING_DIM,
        walk_length=_N2V_WALK_LENGTH,
        num_walks=_N2V_NUM_WALKS,
        p=_N2V_P,
        q=_N2V_Q,
        workers=_N2V_WORKERS,
        seed=42, quiet=True,
    )
    model = n2v.fit(seed=42, window=_N2V_WINDOW, min_count=1, batch_words=4)

    embeddings = {}
    for node_id in G.nodes():
        if node_id in model.wv:
            vec = model.wv[node_id].astype(np.float32)
        else:
            # Node not in vocabulary (isolated) — use zero vector
            continue
        embeddings[node_id] = vec

    logger.info(
        "node2vec_complete",
        nodes=G.number_of_nodes(),
        embedded=len(embeddings),
    )
    return embeddings


class EmbeddingPipeline:
    """
    Full embedding pipeline: load graph → build NX graph → node2vec → store in pgvector.

    Must be run inside Docker (Python 3.11 + numpy available).
    Safe to call incrementally: upserts embeddings rather than bulk-replacing.
    """

    def __init__(self, db: AsyncSession, scope=None):
        self.scope = scope or DEFAULT_SCOPE
        self.db = db

    async def run_full_pipeline(self) -> dict:
        """Rebuild a single comparable space for the scope, within offline resource limits."""
        return await self._train(None)

    async def run_incremental(self, node_ids: list[uuid.UUID]) -> int:
        if not node_ids:
            return 0
        if len(node_ids) > 64:
            raise ValueError("At most 64 refresh seeds per batch")
        stats = await self._train(set(node_ids))
        return stats["embeddings_stored"]

    async def refresh_stale(self, limit=32):
        if not 1 <= limit <= 64:
            raise ValueError("Invalid batch size")
        seeds = await self.db.scalars(text("""
            SELECT s.graph_node_id FROM scap_embedding_status s
            WHERE s.application_id=:application_id AND s.environment_id=:environment_id AND s.is_stale
              AND EXISTS (SELECT FROM graph_edges g
                WHERE g.application_id=s.application_id AND g.environment_id=s.environment_id
                  AND (g.source_node_id=s.graph_node_id OR g.target_node_id=s.graph_node_id)
                  AND g.source_node_id <> g.target_node_id AND g.weight > 0
                  AND g.verification_status IN ('OBSERVED','VERIFIED'))
            ORDER BY s.generated_at NULLS FIRST, s.graph_node_id LIMIT :limit
        """), {**self.scope, "limit": limit})
        return await self.run_incremental(list(seeds))

    async def _train(self, seeds):
        stats = dict(nodes_loaded=0, embeddings_stored=0, embeddings_updated=0, skipped=0)
        key = uuid.uuid5(self.scope["environment_id"], "scap-embeddings")
        if not await self.db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"),
                                    {"key": int.from_bytes(key.bytes[:8], "big", signed=True)}):
            return {**stats, "busy": True}
        edge = GraphEdge
        eligible = select(edge.source_node_id, edge.target_node_id, edge.edge_type, edge.weight).filter_by(
            **self.scope).where(edge.verification_status.in_(["OBSERVED", "VERIFIED"]),
                               edge.source_node_id != edge.target_node_id, edge.weight > 0)
        if seeds is not None:
            ids = set(await self.db.scalars(select(GraphNode.id).filter_by(**self.scope).where(GraphNode.id.in_(seeds))))
            frontier = ids.copy()
            for _ in range(2):
                if not frontier:
                    break
                pairs = await self.db.execute(eligible.where(
                    edge.source_node_id.in_(frontier) | edge.target_node_id.in_(frontier)
                ).order_by(edge.id).limit(2048))
                neighbors = {n for row in pairs for n in row[:2]}
                frontier = set(sorted(neighbors - ids)[:512-len(ids)])
                ids.update(frontier)
            if not ids:
                return stats
        else:
            ids = set(await self.db.scalars(select(GraphNode.id).filter_by(**self.scope).limit(10001)))
            if len(ids) > 10000:
                raise ValueError("Full graph exceeds the 10000-node training budget")
        # Read revisions before edges. Concurrent changes invalidate the resulting snapshot automatically.
        nodes = (await self.db.execute(text("""
            SELECT n.id, n.node_type, n.embedding_revision, e.id AS existing
            FROM graph_nodes n LEFT JOIN embedding_records e ON e.graph_node_id=n.id
              AND e.application_id=n.application_id AND e.model_name='node2vec' AND e.model_version='v1.0'
            WHERE n.application_id=:application_id AND n.environment_id=:environment_id
              AND n.id=ANY(CAST(:ids AS uuid[])) ORDER BY n.id
        """), {**self.scope, "ids": list(ids)})).all()
        stats["nodes_loaded"] = len(nodes)
        cap = 4096 if seeds is not None else 50000
        edges = (await self.db.execute(eligible.where(edge.source_node_id.in_(ids), edge.target_node_id.in_(ids))
                                       .order_by(edge.id).limit(cap + 1))).all()
        if len(edges) > cap:
            raise ValueError("Graph exceeds the training edge budget")
        graph = _build_networkx_graph(nodes, edges)
        graph.remove_nodes_from(list(nx.isolates(graph)))
        if graph.number_of_nodes() < 2:
            return stats
        # Node2Vec allocates second-order transition tables proportional to squared degree.
        if sum(d*d for _, d in graph.degree()) > 2000000:
            raise ValueError("Graph exceeds the transition budget")
        vectors = await asyncio.to_thread(_run_node2vec, graph)
        space = uuid.uuid4()
        for row in nodes:
            vector = vectors.get(str(row.id))
            if vector is None:
                stats["skipped"] += 1
                continue
            written = await self._upsert_embedding(row.id, vector, space_id=space, revision=row.embedding_revision)
            stats["embeddings_stored"] += int(written)
            stats["embeddings_updated"] += int(written and row.existing is not None)
            stats["skipped"] += int(not written)
        return {**stats, "space_id": str(space)}

    async def _upsert_embedding(self, graph_node_id, vector, *, space_id=uuid.UUID(int=0), revision=None):
        vector = np.asarray(vector, dtype=np.float32)
        if vector.shape != (EMBEDDING_DIM,) or not np.isfinite(vector).all() or not np.linalg.norm(vector):
            raise ValueError("Expected a finite nonzero 128-dimensional vector")
        result = await self.db.scalar(text("""
            INSERT INTO embedding_records (id, application_id, graph_node_id, model_name, model_version,
                                            dimension, embedding, space_id, source_revision, generated_at)
            SELECT :id, application_id, id, 'node2vec', 'v1.0', 128, CAST(:vector AS vector),
                   :space, embedding_revision, clock_timestamp() FROM graph_nodes
            WHERE application_id=:application_id AND environment_id=:environment_id AND id=:node
              AND embedding_revision=COALESCE(:revision, embedding_revision)
            ON CONFLICT (graph_node_id, model_name, model_version) DO UPDATE SET
                embedding=EXCLUDED.embedding, dimension=EXCLUDED.dimension, space_id=EXCLUDED.space_id,
                source_revision=EXCLUDED.source_revision, generated_at=EXCLUDED.generated_at
            RETURNING graph_node_id
        """), {**self.scope, "id": uuid.uuid4(), "node": graph_node_id, "space": space_id,
               "revision": revision, "vector": str(vector.tolist())})
        if result is None and revision is None:
            raise ValueError("Embedding node outside scope")
        return result is not None
