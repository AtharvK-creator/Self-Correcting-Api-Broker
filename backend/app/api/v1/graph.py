"""
Graph inspection endpoints.

GET /api/v1/graph/nodes/{node_id}
GET /api/v1/graph/search
GET /api/v1/graph/overview
GET /api/v1/graph/neighborhood/{node_id}
"""

import uuid
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.graph import history
from app.graph.overview import overview
from app.graph.service import GraphService
from app.graph.traversal import MAX_EDGES

from app.database import get_db
from app.auth.scope import scope_of
from app.models.graph import GraphNode, GraphEdge


async def graph_access(application_id: uuid.UUID | None = None,
                       environment_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)):
    # Query parameters can assert the selected scope, never grant access to another.
    scope = scope_of(db)
    if ((application_id and application_id != scope["application_id"])
            or (environment_id and environment_id != scope["environment_id"])):
        raise HTTPException(404, "Graph scope not found")
    try:
        yield
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "57014":
            raise HTTPException(504, "Graph query timed out") from exc
        raise


router = APIRouter(dependencies=[Depends(graph_access)])


@router.get("/graph/nodes/{node_id}", summary="Get graph node by ID")
async def get_graph_node(node_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    node = await db.scalar(select(GraphNode).filter_by(**scope_of(db), id=node_id))
    if not node:
        raise HTTPException(status_code=404, detail="Graph node not found")

    out_edges_result = await db.execute(
        select(GraphEdge).filter_by(**scope_of(db), source_node_id=node_id)
        .order_by(GraphEdge.target_node_id, GraphEdge.edge_type).limit(MAX_EDGES + 1)
    )
    out_edges = out_edges_result.scalars().all()

    return {
        "id": str(node.id),
        "node_type": node.node_type,
        "external_id": node.external_id,
        "label": node.label,
        "attributes": node.attributes,
        "is_truncated": len(out_edges) > MAX_EDGES,
        "outgoing_edges": [
            {
                "id": str(e.id),
                "target_node_id": str(e.target_node_id),
                "edge_type": e.edge_type,
                "weight": e.weight,
            }
            for e in out_edges[:MAX_EDGES]
        ],
        "created_at": node.created_at.isoformat(),
    }


@router.get("/graph/search", summary="Search graph nodes")
async def search_graph_nodes(
    node_type: str | None = Query(None),
    external_id: str | None = Query(None),
    label: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    q = select(GraphNode).filter_by(**scope_of(db)).order_by(GraphNode.id).limit(limit)
    if node_type:
        q = q.where(GraphNode.node_type == node_type.upper())
    if external_id:
        q = q.where(GraphNode.external_id == external_id)
    if label:
        q = q.where(GraphNode.label.ilike(f"%{label}%"))

    result = await db.execute(q)
    nodes = result.scalars().all()
    return [
        {
            "id": str(n.id),
            "node_type": n.node_type,
            "external_id": n.external_id,
            "label": n.label,
            "created_at": n.created_at.isoformat(),
        }
        for n in nodes
    ]


@router.get("/graph/overview", summary="Scoped API totals and active failure clusters")
async def graph_overview(db: AsyncSession = Depends(get_db)):
    return await overview(db, scope_of(db))


@router.get("/graph/neighborhood/{node_id}", summary="Bounded outgoing graph neighborhood")
async def graph_neighborhood(
    node_id: uuid.UUID,
    max_depth: int = Query(2, ge=1, le=3),
    max_frontier: int = Query(25, ge=5, le=50),
    max_nodes: int = Query(50, ge=10, le=100),
    max_edges: int = Query(MAX_EDGES, ge=1, le=MAX_EDGES),
    include_evidence: bool = False,
    after: uuid.UUID | None = Query(None, description="Continue direct children after next_after"),
    db: AsyncSession = Depends(get_db),
):
    """Expand any returned node as a new root. Use after with depth one for sibling pages."""
    if after and max_depth != 1:
        raise HTTPException(422, "Sibling pagination requires max_depth=1")
    started = perf_counter()
    result = await GraphService(db, scope_of(db)).neighborhood(
        node_id, max_depth=max_depth, max_frontier=max_frontier, max_nodes=max_nodes,
        max_edges=max_edges, after=after)
    if not result["nodes"]:
        raise HTTPException(404, "Graph node not found")
    for node in result["nodes"]:
        node.pop("external_id")
    if include_evidence:
        await history.evidence(db, scope_of(db), result["edges"])
    return JSONResponse({"root_id": str(node_id), **result,
                         "execution_time_ms": round((perf_counter() - started) * 1000, 3)})


@router.get("/graph/inspect/{node_id}")
async def inspect_node(node_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await history.inspect_node(db, scope_of(db), node_id)


@router.get("/graph/executions")
async def executions(q: str = Query("", max_length=128),
                     failure_class: str = Query("", max_length=64),
                     hours: int = Query(0, ge=0, le=8760),
                     confidence: float = Query(0, ge=0, le=1),
                     corrections: bool = False, offset: int = Query(0, ge=0, le=1000000),
                     db: AsyncSession = Depends(get_db)):
    return await history.history(db, scope_of(db), q.strip(), failure_class, hours, confidence, corrections, offset)


@router.get("/graph/executions/{correlation_id}")
async def execution(correlation_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await history.execution(db, scope_of(db), correlation_id)
