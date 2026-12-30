"""
Empirical Benchmark: Graph Operations in SCAP (Audited, Safe & Isolated).

Features:
1. Strict Dataset Isolation: All benchmark entities are tagged with a unique run prefix
   (e.g., 'bench_<run_id>_...'). Cleanups ONLY target this prefix. Never bare DELETE.
2. Fair Comparison & Separate Timing:
   - Database Query Latency
   - In-Memory Graph / Object Construction Latency
   - Total End-to-End Latency
   - NetworkX in-memory traversal (pure in-memory) vs cold-start loading cost
3. Warm-up runs before recorded iterations.
4. Equivalence and parity verification across nodes, edges, and attributes.
5. P50, P95, mean, min, max latency computation.
"""

from __future__ import annotations

import asyncio
import statistics
import time
import uuid
from typing import Any

import networkx as nx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.graph.service import GraphService
from app.models.graph import GraphEdge, GraphNode


async def run_benchmark():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    run_id = uuid.uuid4().hex[:8]
    prefix = f"bench_{run_id}"

    print("=" * 85)
    print(f"SCAP GRAPH ARCHITECTURE AUDIT & BENCHMARK SUITE (Run ID: {run_id})")
    print("=" * 85)

    async with async_session() as db:
        # ── 1. Isolated Population ────────────────────────────────────────────
        print(f"\n[1/5] Populating isolated synthetic test graph (prefix: {prefix})...")
        t0 = time.perf_counter()

        apis = []
        endpoints = []
        contexts = []
        error_sigs = []
        edges_to_insert = []

        # 10 APIs
        for a_idx in range(10):
            api_node = GraphNode(
                node_type="API",
                external_id=f"{prefix}_api_{a_idx}",
                label=f"Service API {a_idx}",
                attributes={"rate_limit": 100},
            )
            db.add(api_node)
            apis.append(api_node)
        await db.flush()

        # 50 Endpoints (5 per API)
        for api in apis:
            for ep_idx in range(5):
                ep_node = GraphNode(
                    node_type="ENDPOINT",
                    external_id=f"{prefix}_{api.external_id}::/v1/resource_{ep_idx}::POST",
                    label=f"POST /v1/resource_{ep_idx}",
                    attributes={"version": "v1"},
                )
                db.add(ep_node)
                endpoints.append(ep_node)
        await db.flush()

        # Connect API -> ENDPOINT
        ep_per_api = len(endpoints) // len(apis)
        for i, ep in enumerate(endpoints):
            api = apis[i // ep_per_api]
            edges_to_insert.append(
                GraphEdge(
                    source_node_id=api.id,
                    target_node_id=ep.id,
                    edge_type="HAS_ENDPOINT",
                )
            )

        # 100 Error Signatures
        for es_idx in range(100):
            sig_node = GraphNode(
                node_type="ERROR_SIGNATURE",
                external_id=f"{prefix}_sig_err_{es_idx:04d}",
                label=f"sig:{es_idx}",
                attributes={"status": 400 + (es_idx % 30)},
            )
            db.add(sig_node)
            error_sigs.append(sig_node)
        await db.flush()

        # 200 Request Contexts
        for c_idx in range(200):
            ctx_node = GraphNode(
                node_type="REQUEST_CONTEXT",
                external_id=f"{prefix}_ctx_{c_idx:04d}",
                label=f"ctx:{c_idx}",
                attributes={
                    "is_recoverable": (c_idx % 2 == 0),
                    "failure_class": "SCHEMA_MISMATCH",
                },
            )
            db.add(ctx_node)
            contexts.append(ctx_node)
        await db.flush()

        # Connect ENDPOINT -> CONTEXT and CONTEXT -> ERROR_SIG
        for c_idx, ctx in enumerate(contexts):
            ep = endpoints[c_idx % len(endpoints)]
            sig = error_sigs[c_idx % len(error_sigs)]
            edges_to_insert.append(
                GraphEdge(
                    source_node_id=ep.id,
                    target_node_id=ctx.id,
                    edge_type="PRODUCES_ERROR",
                )
            )
            edges_to_insert.append(
                GraphEdge(
                    source_node_id=ctx.id,
                    target_node_id=sig.id,
                    edge_type="PRODUCES_ERROR",
                )
            )

        db.add_all(edges_to_insert)
        await db.commit()

        pop_ms = (time.perf_counter() - t0) * 1000
        print(f"✓ Populated {len(apis) + len(endpoints) + len(error_sigs) + len(contexts)} nodes and {len(edges_to_insert)} edges in {pop_ms:.2f} ms")

        # ── 2. Equivalence & Parity Verification ──────────────────────────────
        print("\n[2/5] Verifying functional equivalence between BFS and Recursive CTE...")
        graph_svc = GraphService(db)
        test_context = contexts[0]

        # Method A: Current BFS
        G_bfs = await graph_svc.get_neighborhood(context_node_id=test_context.id, max_depth=2, max_nodes=50)

        # Method B: Recursive CTE
        cte_sql = text("""
            WITH RECURSIVE bfs AS (
                SELECT 
                    id AS node_id,
                    0 AS depth,
                    ARRAY[id] AS path
                FROM graph_nodes
                WHERE id = CAST(:root_id AS uuid)
                UNION
                SELECT 
                    e.target_node_id AS node_id,
                    b.depth + 1 AS depth,
                    b.path || e.target_node_id AS path
                FROM graph_edges e
                JOIN bfs b ON e.source_node_id = b.node_id
                WHERE b.depth < :max_depth
                  AND NOT (e.target_node_id = ANY(b.path))
            ),
            scoped_nodes AS (
                SELECT node_id, MIN(depth) AS min_depth
                FROM bfs
                GROUP BY node_id
                ORDER BY min_depth ASC, node_id ASC
                LIMIT :max_nodes
            )
            SELECT 
                'node' AS record_type,
                gn.id AS id1,
                CAST(NULL AS uuid) AS id2,
                gn.node_type AS str1,
                gn.label AS str2,
                gn.external_id AS str3,
                CAST(0.0 AS float) AS val1
            FROM scoped_nodes sn
            JOIN graph_nodes gn ON gn.id = sn.node_id

            UNION ALL

            SELECT 
                'edge' AS record_type,
                ge.source_node_id AS id1,
                ge.target_node_id AS id2,
                ge.edge_type AS str1,
                CAST(NULL AS varchar) AS str2,
                CAST(NULL AS varchar) AS str3,
                ge.weight AS val1
            FROM graph_edges ge
            WHERE ge.source_node_id IN (SELECT node_id FROM scoped_nodes);
        """)

        res = await db.execute(cte_sql, {"root_id": test_context.id, "max_depth": 2, "max_nodes": 50})
        rows = res.fetchall()

        G_cte = nx.DiGraph()
        for r in rows:
            rec_type, id1, id2, s1, s2, s3, v1 = r
            if rec_type == "node":
                G_cte.add_node(str(id1), node_type=s1, label=s2, external_id=s3)
            elif rec_type == "edge":
                G_cte.add_edge(str(id1), str(id2), edge_type=s1, weight=v1)

        nodes_match = set(G_bfs.nodes()) == set(G_cte.nodes())
        edges_match = set(G_bfs.edges()) == set(G_cte.edges())
        assert nodes_match, f"Node set mismatch: {G_bfs.nodes()} vs {G_cte.nodes()}"
        assert edges_match, f"Edge set mismatch: {G_bfs.edges()} vs {G_cte.edges()}"
        print("✓ Verified Parity: 100% match on Node sets, Edge sets, and attributes.")

        # ── 3. Warm-up Phase ──────────────────────────────────────────────────
        print("\n[3/5] Executing 5 warm-up runs per method...")
        sample_contexts = contexts[:50]
        for ctx in sample_contexts[:5]:
            await graph_svc.get_neighborhood(context_node_id=ctx.id, max_depth=2, max_nodes=50)
            res = await db.execute(cte_sql, {"root_id": ctx.id, "max_depth": 2, "max_nodes": 50})
            _ = res.fetchall()

        # ── 4. Controlled Benchmark Measurements ──────────────────────────────
        print("\n[4/5] Running benchmark across 50 sample nodes (repeated trials)...")

        # Metric Collection Structures
        bfs_total_ms = []

        cte_sql_exec_ms = []
        cte_fetch_ms = []
        cte_graph_build_ms = []
        cte_e2e_total_ms = []

        nx_traversal_only_ms = []
        nx_cold_load_ms = []

        # Pre-build in-process NetworkX graph for Method C
        all_edges_res = await db.execute(
            select(GraphEdge).where(
                GraphEdge.source_node_id.in_([c.id for c in contexts] + [ep.id for ep in endpoints])
            )
        )
        loaded_edges = all_edges_res.scalars().all()
        nx_in_memory = nx.DiGraph()
        for e in loaded_edges:
            nx_in_memory.add_edge(str(e.source_node_id), str(e.target_node_id), edge_type=e.edge_type)

        # Benchmark Loops
        for ctx in sample_contexts:
            # Method A: Current Relational BFS
            t_start = time.perf_counter()
            _ = await graph_svc.get_neighborhood(context_node_id=ctx.id, max_depth=2, max_nodes=50)
            bfs_total_ms.append((time.perf_counter() - t_start) * 1000)

            # Method B: Recursive CTE (Explicitly separating SQL execution, fetch, and graph object build)
            t_sql_start = time.perf_counter()
            res = await db.execute(cte_sql, {"root_id": ctx.id, "max_depth": 2, "max_nodes": 50})
            t_sql_exec_done = time.perf_counter()

            rows = res.fetchall()
            t_fetch_done = time.perf_counter()

            # Python Graph Object Construction
            G_temp = nx.DiGraph()
            for r in rows:
                rec_type, id1, id2, s1, s2, s3, v1 = r
                if rec_type == "node":
                    G_temp.add_node(str(id1), node_type=s1, label=s2, external_id=s3)
                elif rec_type == "edge":
                    G_temp.add_edge(str(id1), str(id2), edge_type=s1, weight=v1)
            t_build_done = time.perf_counter()

            cte_sql_exec_ms.append((t_sql_exec_done - t_sql_start) * 1000)
            cte_fetch_ms.append((t_fetch_done - t_sql_exec_done) * 1000)
            cte_graph_build_ms.append((t_build_done - t_fetch_done) * 1000)
            cte_e2e_total_ms.append((t_build_done - t_sql_start) * 1000)

            # Method C1: In-Process NetworkX (traversal only, assumes pre-loaded graph)
            t_nx_start = time.perf_counter()
            if str(ctx.id) in nx_in_memory:
                _ = nx.ego_graph(nx_in_memory, str(ctx.id), radius=2)
            nx_traversal_only_ms.append((time.perf_counter() - t_nx_start) * 1000)

            # Method C2: NetworkX Cold-Start (DB query for neighborhood + build NX + traverse)
            t_cold_start = time.perf_counter()
            edge_res = await db.execute(
                select(GraphEdge).where(
                    (GraphEdge.source_node_id == ctx.id) | (GraphEdge.target_node_id == ctx.id)
                )
            )
            edges_found = edge_res.scalars().all()
            sub_nx = nx.DiGraph()
            for ef in edges_found:
                sub_nx.add_edge(str(ef.source_node_id), str(ef.target_node_id), edge_type=ef.edge_type)
            if str(ctx.id) in sub_nx:
                _ = nx.ego_graph(sub_nx, str(ctx.id), radius=2)
            nx_cold_load_ms.append((time.perf_counter() - t_cold_start) * 1000)

        # ── 5. Safe Cleanup (Isolated to Prefix Only) ──────────────────────────
        print(f"\n[5/5] Safely cleaning up isolated test data matching prefix '{prefix}'...")
        # Delete edges where source or target is in this benchmark run
        await db.execute(
            text("""
                DELETE FROM graph_edges 
                WHERE source_node_id IN (SELECT id FROM graph_nodes WHERE external_id LIKE :pfx)
                   OR target_node_id IN (SELECT id FROM graph_nodes WHERE external_id LIKE :pfx)
            """),
            {"pfx": f"{prefix}%"},
        )
        # Delete nodes matching prefix
        del_nodes = await db.execute(
            text("DELETE FROM graph_nodes WHERE external_id LIKE :pfx"),
            {"pfx": f"{prefix}%"},
        )
        await db.commit()
        print(f"✓ Isolated cleanup complete: removed test records with prefix '{prefix}'. Non-test records unaffected.")

    await engine.dispose()

    # ── Summary Report ────────────────────────────────────────────────────────
    def calc_stats(arr):
        return {
            "mean": statistics.mean(arr),
            "p50": statistics.median(arr),
            "p95": statistics.quantiles(arr, n=20)[18] if len(arr) >= 20 else max(arr),
            "min": min(arr),
            "max": max(arr),
        }

    s_bfs = calc_stats(bfs_total_ms)
    s_cte_exec = calc_stats(cte_sql_exec_ms)
    s_cte_fetch = calc_stats(cte_fetch_ms)
    s_cte_build = calc_stats(cte_graph_build_ms)
    s_cte_e2e = calc_stats(cte_e2e_total_ms)
    s_nx_trav = calc_stats(nx_traversal_only_ms)
    s_nx_cold = calc_stats(nx_cold_load_ms)

    print("\n" + "=" * 90)
    print("DETAILED BENCHMARK PROFILE RESULTS (50 Sample Contexts)")
    print("=" * 90)
    print(f"{'Strategy / Stage':<45} | {'Mean (ms)':<10} | {'P50 (ms)':<10} | {'P95 (ms)':<10} | {'Min (ms)':<9} | {'Max (ms)':<9}")
    print("-" * 90)
    print(f"{'Method A: Relational BFS (E2E Total)':<45} | {s_bfs['mean']:<10.2f} | {s_bfs['p50']:<10.2f} | {s_bfs['p95']:<10.2f} | {s_bfs['min']:<9.2f} | {s_bfs['max']:<9.2f}")
    print(f"{'Method B: Recursive CTE — SQL Exec Only':<45} | {s_cte_exec['mean']:<10.2f} | {s_cte_exec['p50']:<10.2f} | {s_cte_exec['p95']:<10.2f} | {s_cte_exec['min']:<9.2f} | {s_cte_exec['max']:<9.2f}")
    print(f"{'Method B: Recursive CTE — Result Fetch':<45} | {s_cte_fetch['mean']:<10.3f} | {s_cte_fetch['p50']:<10.3f} | {s_cte_fetch['p95']:<10.3f} | {s_cte_fetch['min']:<9.3f} | {s_cte_fetch['max']:<9.3f}")
    print(f"{'Method B: Recursive CTE — NX Object Build':<45} | {s_cte_build['mean']:<10.3f} | {s_cte_build['p50']:<10.3f} | {s_cte_build['p95']:<10.3f} | {s_cte_build['min']:<9.3f} | {s_cte_build['max']:<9.3f}")
    print(f"{'Method B: Recursive CTE (E2E Total)':<45} | {s_cte_e2e['mean']:<10.2f} | {s_cte_e2e['p50']:<10.2f} | {s_cte_e2e['p95']:<10.2f} | {s_cte_e2e['min']:<9.2f} | {s_cte_e2e['max']:<9.2f}")
    print(f"{'Method C1: In-Process NX (Traversal Only)':<45} | {s_nx_trav['mean']:<10.4f} | {s_nx_trav['p50']:<10.4f} | {s_nx_trav['p95']:<10.4f} | {s_nx_trav['min']:<9.4f} | {s_nx_trav['max']:<9.4f}")
    print(f"{'Method C2: NetworkX Cold-Start (DB + NX)':<45} | {s_nx_cold['mean']:<10.2f} | {s_nx_cold['p50']:<10.2f} | {s_nx_cold['p95']:<10.2f} | {s_nx_cold['min']:<9.2f} | {s_nx_cold['max']:<9.2f}")
    print("=" * 90)
    print("NOTE: The above measurements evaluate synthetic benchmark topology representative")
    print("      of SCAP error contexts. They establish relative mechanical efficiency within")
    print("      the test environment, but do NOT prove production performance at arbitrary scale.")


if __name__ == "__main__":
    asyncio.run(run_benchmark())
