"""
Tests for GraphService and Recursive CTE Traversal — Phase 7.

Validates:
1. Empty graph handling
2. Missing / nonexistent root node handling
3. Isolated node (no edges)
4. Linear chain traversal and depth limiting (max_depth=1 vs max_depth=2)
5. Fan-out and max_nodes bounding
6. Cycle handling (A -> B -> C -> A) and self-loops (A -> A)
7. Attribute integrity (node_type, label, external_id, edge_type, weight)
8. Duplicate paths (DAG diamond: R -> A -> D and R -> B -> D)
9. Deterministic tie-breaking on equal depth
10. Parameter clamping (safe bounds on negative/excessive inputs)
11. Disconnected nodes
"""

import uuid
import pytest
import networkx as nx
from sqlalchemy import text
from app.models.graph import GraphNode, GraphEdge
from app.graph.service import GraphService


@pytest.mark.asyncio
async def test_get_neighborhood_missing_node(db_session):
    """Calling get_neighborhood with a nonexistent UUID returns an empty graph."""
    svc = GraphService(db_session)
    non_existent = uuid.uuid4()
    G = await svc.get_neighborhood(context_node_id=non_existent, max_depth=2, max_nodes=50)

    assert isinstance(G, nx.DiGraph)
    assert G.number_of_nodes() == 0
    assert G.number_of_edges() == 0


@pytest.mark.asyncio
async def test_get_neighborhood_isolated_node(db_session):
    """Calling get_neighborhood on an isolated node returns 1 node and 0 edges."""
    node = GraphNode(
        node_type="REQUEST_CONTEXT",
        external_id="iso_node_01",
        label="Isolated Context",
        attributes={"status": 404},
    )
    db_session.add(node)
    await db_session.flush()

    svc = GraphService(db_session)
    G = await svc.get_neighborhood(context_node_id=node.id, max_depth=2, max_nodes=50)

    assert G.number_of_nodes() == 1
    assert G.number_of_edges() == 0
    assert str(node.id) in G
    assert G.nodes[str(node.id)]["node_type"] == "REQUEST_CONTEXT"
    assert G.nodes[str(node.id)]["label"] == "Isolated Context"
    assert G.nodes[str(node.id)]["external_id"] == "iso_node_01"


@pytest.mark.asyncio
async def test_get_neighborhood_depth_bounding(db_session):
    """Verify max_depth boundaries on a chain: A -> B -> C -> D."""
    nA = GraphNode(node_type="API", external_id="chain_A", label="A")
    nB = GraphNode(node_type="ENDPOINT", external_id="chain_B", label="B")
    nC = GraphNode(node_type="REQUEST_CONTEXT", external_id="chain_C", label="C")
    nD = GraphNode(node_type="ERROR_TYPE", external_id="chain_D", label="D")
    db_session.add_all([nA, nB, nC, nD])
    await db_session.flush()

    e1 = GraphEdge(source_node_id=nA.id, target_node_id=nB.id, edge_type="HAS_ENDPOINT", weight=1.0)
    e2 = GraphEdge(source_node_id=nB.id, target_node_id=nC.id, edge_type="PRODUCES_ERROR", weight=1.0)
    e3 = GraphEdge(source_node_id=nC.id, target_node_id=nD.id, edge_type="HAS_SCHEMA_FIELD", weight=1.0)
    db_session.add_all([e1, e2, e3])
    await db_session.flush()

    svc = GraphService(db_session)

    # Depth 0: only root node A
    G_depth0 = await svc.get_neighborhood(context_node_id=nA.id, max_depth=0, max_nodes=50)
    assert set(G_depth0) == {str(nA.id)}
    assert G_depth0.nodes[str(nA.id)]["node_type"] == "API"

    # Depth 1: includes A and B with full attributes
    G_depth1 = await svc.get_neighborhood(context_node_id=nA.id, max_depth=1, max_nodes=50)
    assert G_depth1.nodes[str(nA.id)]["node_type"] == "API"
    assert G_depth1.nodes[str(nB.id)]["node_type"] == "ENDPOINT"

    # Depth 2: includes A, B, and C with full attributes
    G_depth2 = await svc.get_neighborhood(context_node_id=nA.id, max_depth=2, max_nodes=50)
    assert G_depth2.nodes[str(nA.id)]["node_type"] == "API"
    assert G_depth2.nodes[str(nB.id)]["node_type"] == "ENDPOINT"
    assert G_depth2.nodes[str(nC.id)]["node_type"] == "REQUEST_CONTEXT"


@pytest.mark.asyncio
async def test_get_neighborhood_max_nodes_limit(db_session):
    """Verify max_nodes limit strictly bounds returned visited node count."""
    root = GraphNode(node_type="API", external_id="fan_root", label="Root")
    db_session.add(root)
    await db_session.flush()

    children = []
    edges = []
    for i in range(10):
        child = GraphNode(node_type="ENDPOINT", external_id=f"fan_child_{i}", label=f"Child {i}")
        db_session.add(child)
        children.append(child)
    await db_session.flush()

    for child in children:
        edges.append(GraphEdge(source_node_id=root.id, target_node_id=child.id, edge_type="HAS_ENDPOINT"))
    db_session.add_all(edges)
    await db_session.flush()

    svc = GraphService(db_session)
    G_capped = await svc.get_neighborhood(context_node_id=root.id, max_depth=1, max_nodes=3)

    # At most 3 nodes should have full attributes (the scoped visited nodes)
    nodes_with_attrs = [n for n in G_capped.nodes if G_capped.nodes[n].get("node_type")]
    assert len(G_capped) == len(nodes_with_attrs) == 3
    assert str(root.id) in nodes_with_attrs


@pytest.mark.asyncio
async def test_get_neighborhood_cycle_handling(db_session):
    """Verify cyclic topology A -> B -> C -> A terminates cleanly without infinite loops."""
    nA = GraphNode(node_type="API", external_id="cyc_A", label="A")
    nB = GraphNode(node_type="ENDPOINT", external_id="cyc_B", label="B")
    nC = GraphNode(node_type="REQUEST_CONTEXT", external_id="cyc_C", label="C")
    db_session.add_all([nA, nB, nC])
    await db_session.flush()

    e1 = GraphEdge(source_node_id=nA.id, target_node_id=nB.id, edge_type="HAS_ENDPOINT")
    e2 = GraphEdge(source_node_id=nB.id, target_node_id=nC.id, edge_type="PRODUCES_ERROR")
    e3 = GraphEdge(source_node_id=nC.id, target_node_id=nA.id, edge_type="SIMILAR_CONTEXT")  # cycle
    db_session.add_all([e1, e2, e3])
    await db_session.flush()

    svc = GraphService(db_session)
    G = await svc.get_neighborhood(context_node_id=nA.id, max_depth=3, max_nodes=50)

    nodes_with_attrs = {n for n in G.nodes if G.nodes[n].get("node_type")}
    assert nodes_with_attrs == {str(nA.id), str(nB.id), str(nC.id)}
    assert G.number_of_edges() == 3


@pytest.mark.asyncio
async def test_get_neighborhood_self_loop(db_session):
    """Verify self-loop A -> A terminates and includes self-loop edge."""
    nA = GraphNode(node_type="API", external_id="self_A", label="A")
    db_session.add(nA)
    await db_session.flush()

    e = GraphEdge(source_node_id=nA.id, target_node_id=nA.id, edge_type="SIMILAR_CONTEXT")
    db_session.add(e)
    await db_session.flush()

    svc = GraphService(db_session)
    G = await svc.get_neighborhood(context_node_id=nA.id, max_depth=2, max_nodes=10)

    assert str(nA.id) in G
    assert (str(nA.id), str(nA.id)) in G.edges()


@pytest.mark.asyncio
async def test_get_neighborhood_duplicate_paths_dag(db_session):
    """Verify DAG diamond where D is reachable via R -> A -> D and R -> B -> D."""
    nR = GraphNode(node_type="API", external_id="dag_R", label="R")
    nA = GraphNode(node_type="ENDPOINT", external_id="dag_A", label="A")
    nB = GraphNode(node_type="ENDPOINT", external_id="dag_B", label="B")
    nD = GraphNode(node_type="REQUEST_CONTEXT", external_id="dag_D", label="D")
    db_session.add_all([nR, nA, nB, nD])
    await db_session.flush()

    edges = [
        GraphEdge(source_node_id=nR.id, target_node_id=nA.id, edge_type="HAS_ENDPOINT"),
        GraphEdge(source_node_id=nR.id, target_node_id=nB.id, edge_type="HAS_ENDPOINT"),
        GraphEdge(source_node_id=nA.id, target_node_id=nD.id, edge_type="PRODUCES_ERROR"),
        GraphEdge(source_node_id=nB.id, target_node_id=nD.id, edge_type="PRODUCES_ERROR"),
    ]
    db_session.add_all(edges)
    await db_session.flush()

    svc = GraphService(db_session)
    G = await svc.get_neighborhood(context_node_id=nR.id, max_depth=2, max_nodes=50)

    nodes_with_attrs = {n for n in G.nodes if G.nodes[n].get("node_type")}
    assert nodes_with_attrs == {str(nR.id), str(nA.id), str(nB.id), str(nD.id)}
    assert (str(nA.id), str(nD.id)) in G.edges()
    assert (str(nB.id), str(nD.id)) in G.edges()


@pytest.mark.asyncio
async def test_get_neighborhood_deterministic_tie_breaking(db_session):
    """Verify deterministic node selection when multiple nodes have identical depth."""
    root = GraphNode(node_type="API", external_id="tie_root", label="Root")
    db_session.add(root)
    await db_session.flush()

    # Create 5 children at depth 1
    children = [
        GraphNode(node_type="ENDPOINT", external_id=f"tie_child_{i:02d}", label=f"Child {i}")
        for i in range(5)
    ]
    db_session.add_all(children)
    await db_session.flush()

    for child in children:
        db_session.add(GraphEdge(source_node_id=root.id, target_node_id=child.id, edge_type="HAS_ENDPOINT"))
    await db_session.flush()

    svc = GraphService(db_session)

    # Run twice with max_nodes=3 (should pick root + exactly 2 deterministic children)
    G1 = await svc.get_neighborhood(context_node_id=root.id, max_depth=1, max_nodes=3)
    G2 = await svc.get_neighborhood(context_node_id=root.id, max_depth=1, max_nodes=3)

    attrs1 = {n for n in G1.nodes if G1.nodes[n].get("node_type")}
    attrs2 = {n for n in G2.nodes if G2.nodes[n].get("node_type")}

    assert attrs1 == attrs2, f"Tie-breaking was non-deterministic: {attrs1} vs {attrs2}"
    assert len(attrs1) == 3


@pytest.mark.asyncio
async def test_get_neighborhood_parameter_clamping(db_session):
    """Verify negative depth and excessive bounds are safely clamped without throwing."""
    root = GraphNode(node_type="API", external_id="clamp_root", label="Root")
    db_session.add(root)
    await db_session.flush()

    svc = GraphService(db_session)

    # Negative depth clamped to 0
    G_neg = await svc.get_neighborhood(context_node_id=root.id, max_depth=-5, max_nodes=10)
    assert str(root.id) in G_neg

    # Excessive depth clamped to safe max
    G_big = await svc.get_neighborhood(context_node_id=root.id, max_depth=999, max_nodes=9999)
    assert str(root.id) in G_big


@pytest.mark.asyncio
async def test_get_neighborhood_attribute_integrity(db_session):
    """Verify all node attributes and edge weights/types are correctly populated in NetworkX."""
    u = GraphNode(node_type="API", external_id="attr_u", label="Source Node")
    v = GraphNode(node_type="ENDPOINT", external_id="attr_v", label="Target Node")
    db_session.add_all([u, v])
    await db_session.flush()

    edge = GraphEdge(source_node_id=u.id, target_node_id=v.id, edge_type="HAS_ENDPOINT", weight=2.75)
    db_session.add(edge)
    await db_session.flush()

    svc = GraphService(db_session)
    G = await svc.get_neighborhood(context_node_id=u.id, max_depth=1, max_nodes=10)

    assert G.nodes[str(u.id)]["node_type"] == "API"
    assert G.nodes[str(u.id)]["label"] == "Source Node"
    assert G.nodes[str(u.id)]["external_id"] == "attr_u"

    assert G.nodes[str(v.id)]["node_type"] == "ENDPOINT"
    assert G.nodes[str(v.id)]["label"] == "Target Node"
    assert G.nodes[str(v.id)]["external_id"] == "attr_v"

    assert G.edges[str(u.id), str(v.id)]["edge_type"] == "HAS_ENDPOINT"
    assert G.edges[str(u.id), str(v.id)]["weight"] == 2.75


@pytest.mark.asyncio
async def test_cte_vs_bfs_postgresql_parity():
    """Directly execute and compare CTE vs BFS on PostgreSQL (if available) with rollback isolation."""
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from app.config import get_settings
    from app.failures.patterns import DEFAULT_SCOPE

    settings = get_settings()
    if not settings.database_url or "postgresql" not in settings.database_url:
        pytest.skip("PostgreSQL database URL not configured; skipping live CTE parity test.")

    try:
        engine = create_async_engine(settings.database_url, echo=False)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with async_session() as session:
            # Build an isolated test topology:
            # - Root R with self-loop
            # - Diamond DAG to C: R -> A -> C, R -> B -> C
            # - Cycle from C back to R: C -> R
            # - Frontier node D at depth 3: C -> D (with max_depth=2, D should be frontier target)
            # - Completely disconnected node X and edge X -> Y (must NOT be returned)
            uid = uuid.uuid4().hex[:6]
            nR = GraphNode(**DEFAULT_SCOPE, node_type="API", external_id=f"pfx_par_R_{uid}", label="R", attributes={"k": "v_r"})
            nA = GraphNode(**DEFAULT_SCOPE, node_type="ENDPOINT", external_id=f"pfx_par_A_{uid}", label="A", attributes={"k": "v_a"})
            nB = GraphNode(**DEFAULT_SCOPE, node_type="ENDPOINT", external_id=f"pfx_par_B_{uid}", label="B", attributes={"k": "v_b"})
            nC = GraphNode(**DEFAULT_SCOPE, node_type="REQUEST_CONTEXT", external_id=f"pfx_par_C_{uid}", label="C", attributes={"k": "v_c"})
            nD = GraphNode(**DEFAULT_SCOPE, node_type="ERROR_TYPE", external_id=f"pfx_par_D_{uid}", label="D", attributes={"k": "v_d"})
            nX = GraphNode(**DEFAULT_SCOPE, node_type="API", external_id=f"pfx_par_X_{uid}", label="X_discon", attributes={"k": "v_x"})
            nY = GraphNode(**DEFAULT_SCOPE, node_type="ENDPOINT", external_id=f"pfx_par_Y_{uid}", label="Y_discon", attributes={"k": "v_y"})
            session.add_all([nR, nA, nB, nC, nD, nX, nY])
            await session.flush()

            edges = [
                GraphEdge(source_node_id=nR.id, target_node_id=nR.id, edge_type="SIMILAR_CONTEXT", weight=0.1), # Self-loop
                GraphEdge(source_node_id=nR.id, target_node_id=nA.id, edge_type="HAS_ENDPOINT", weight=1.0),
                GraphEdge(source_node_id=nR.id, target_node_id=nB.id, edge_type="HAS_ENDPOINT", weight=1.0),
                GraphEdge(source_node_id=nA.id, target_node_id=nC.id, edge_type="PRODUCES_ERROR", weight=1.0),
                GraphEdge(source_node_id=nB.id, target_node_id=nC.id, edge_type="PRODUCES_ERROR", weight=1.0), # DAG diamond
                GraphEdge(source_node_id=nC.id, target_node_id=nR.id, edge_type="SIMILAR_CONTEXT", weight=0.5), # Cycle back to R
                GraphEdge(source_node_id=nC.id, target_node_id=nD.id, edge_type="HAS_SCHEMA_FIELD", weight=1.0), # Frontier edge
                GraphEdge(source_node_id=nX.id, target_node_id=nY.id, edge_type="HAS_ENDPOINT", weight=1.0), # Disconnected edge
            ]
            session.add_all(edges)
            await session.flush()

            svc = GraphService(session)

            async def reference(*, context_node_id, max_depth, max_nodes):
                from app.graph.traversal import portable_slice
                result = await portable_slice(session, DEFAULT_SCOPE, context_node_id, max_depth,
                                              25, max_nodes, 500, None)
                return svc._as_graph(result)

            # 1. Full Traversal Parity (max_depth=2, max_nodes=50)
            G_cte = await svc.get_neighborhood(context_node_id=nR.id, max_depth=2, max_nodes=50)
            G_bfs = await reference(context_node_id=nR.id, max_depth=2, max_nodes=50)

            # Assert node sets match exactly
            assert set(G_cte.nodes()) == set(G_bfs.nodes())

            # Assert edge sets match exactly
            assert set(G_cte.edges()) == set(G_bfs.edges())

            # Assert disconnected nodes X and Y are NOT in graph
            assert str(nX.id) not in G_cte and str(nX.id) not in G_bfs
            assert str(nY.id) not in G_cte and str(nY.id) not in G_bfs

            # Assert self-loop is present in both
            assert (str(nR.id), str(nR.id)) in G_cte.edges()
            assert (str(nR.id), str(nR.id)) in G_bfs.edges()

            # Phase 4 excludes frontier stubs and reports the first omitted depth.
            assert str(nD.id) not in G_cte and str(nD.id) not in G_bfs
            assert G_cte.graph == G_bfs.graph
            assert G_cte.graph["truncated_at_depth"] == 3

            # Assert visited node attributes match
            for n in [str(nR.id), str(nA.id), str(nB.id), str(nC.id)]:
                assert G_cte.nodes[n] == G_bfs.nodes[n]

            # Assert edge attributes match
            for u_id, v_id in G_cte.edges():
                assert G_cte.edges[u_id, v_id] == G_bfs.edges[u_id, v_id]

            # 2. Deterministic Truncation Parity under small max_nodes (max_nodes=2)
            G_cte_trunc = await svc.get_neighborhood(context_node_id=nR.id, max_depth=2, max_nodes=2)
            G_bfs_trunc = await reference(context_node_id=nR.id, max_depth=2, max_nodes=2)

            cte_visited = {n for n in G_cte_trunc.nodes if G_cte_trunc.nodes[n].get("node_type")}
            bfs_visited = {n for n in G_bfs_trunc.nodes if G_bfs_trunc.nodes[n].get("node_type")}
            assert cte_visited == bfs_visited, f"Visited set mismatch under truncation: {cte_visited} vs {bfs_visited}"
            assert len(cte_visited) == 2

            # 3. Nonexistent root node parity
            non_existent_uuid = uuid.uuid4()
            G_cte_none = await svc.get_neighborhood(context_node_id=non_existent_uuid, max_depth=2, max_nodes=50)
            G_bfs_none = await reference(context_node_id=non_existent_uuid, max_depth=2, max_nodes=50)
            assert G_cte_none.number_of_nodes() == 0 and G_bfs_none.number_of_nodes() == 0
            assert G_cte_none.number_of_edges() == 0 and G_bfs_none.number_of_edges() == 0

            # 4. Zero depth parity (max_depth=0)
            G_cte_d0 = await svc.get_neighborhood(context_node_id=nR.id, max_depth=0, max_nodes=50)
            G_bfs_d0 = await reference(context_node_id=nR.id, max_depth=0, max_nodes=50)
            cte_d0_visited = {n for n in G_cte_d0.nodes if G_cte_d0.nodes[n].get("node_type")}
            bfs_d0_visited = {n for n in G_bfs_d0.nodes if G_bfs_d0.nodes[n].get("node_type")}
            assert cte_d0_visited == bfs_d0_visited == {str(nR.id)}

            # Roll back so nothing is committed to the database
            await session.rollback()
        await engine.dispose()
    except OSError as exc:
        pytest.skip(f"PostgreSQL unavailable: {exc}")

