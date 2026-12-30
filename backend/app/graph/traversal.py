"""Bounded outgoing breadth-first slices. PostgreSQL reads one consistent snapshot."""
from collections import Counter
from functools import lru_cache

from sqlalchemy import case, func, select, text

from app.models.events import FailurePattern
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import RecoveryCase

MAX_EDGES = 500
TIMEOUT = text("SET LOCAL statement_timeout = '2000ms'")


@lru_cache(maxsize=10)
def traversal_sql(depth: int, paged: bool):
    """Unroll only a small, validated number of levels. Never enumerate paths.

    Each window counts distinct eligible targets across the entire previous
    frontier. Only the ordered, budgeted rows enter the next materialized level.
    Scope FKs on both edge endpoints guarantee ownership during expansion.
    """
    if not 0 <= depth <= 4:
        raise ValueError("Invalid depth")
    parts = ["""f0 AS MATERIALIZED (
        SELECT id, 0 AS d, 0 AS skipped FROM graph_nodes
        WHERE id=:root AND application_id=:application_id AND environment_id=:environment_id
    )""", "v0 AS (SELECT * FROM f0)"]
    for level in range(1, depth + 1):
        prev = level - 1
        cursor = "AND e.target_node_id > :after" if level == 1 and paged else ""
        # Count the candidates before LIMIT to report exact overflow, including
        # the case where the remaining global budget is smaller than the frontier.
        budget = f"LEAST(:width, :cap - (SELECT count(*) FROM v{prev}))"
        parts.append(f"""f{level} AS MATERIALIZED (
            SELECT e.target_node_id AS id, {level} AS d,
                   GREATEST(0, count(*) OVER () - {budget}) AS skipped
            FROM f{prev} p JOIN graph_edges e ON e.source_node_id=p.id
            WHERE e.application_id=:application_id AND e.environment_id=:environment_id
              AND e.target_node_id NOT IN (SELECT id FROM v{prev}) {cursor}
            GROUP BY e.target_node_id ORDER BY e.target_node_id
            LIMIT {budget}
        )""")
        parts.append(f"v{level} AS (SELECT * FROM v{prev} UNION ALL SELECT * FROM f{level})")
    parts.append(f"visited AS MATERIALIZED (SELECT * FROM v{depth})")
    # A boundary probe distinguishes a fully exhausted graph from a depth or
    # node limit hit exactly. Back edges and self loops do not imply truncation.
    boundary_cursor = "AND (s.d > 0 OR e.target_node_id > :after)" if paged else ""
    parts.append(f"""boundary AS (
        SELECT EXISTS (
            SELECT FROM graph_edges e JOIN visited s ON s.id=e.source_node_id
            WHERE s.d=(SELECT max(d) FROM visited)
              AND e.application_id=:application_id AND e.environment_id=:environment_id
              AND e.target_node_id NOT IN (SELECT id FROM visited) {boundary_cursor}
        ) AS more
    )""")
    parts.append("""links AS (
        SELECT s.d, e.source_node_id, e.target_node_id, e.edge_type, e.weight, e.evidence_count
        FROM visited s JOIN graph_edges e ON s.id=e.source_node_id
        WHERE e.application_id=:application_id AND e.environment_id=:environment_id
          -- Keep a hashed membership test instead of a second nested loop over
          -- all selected nodes for every outgoing edge.
          AND (e.target_node_id IN (SELECT id FROM visited)) IS TRUE
        ORDER BY s.d, e.source_node_id, e.target_node_id, e.edge_type
        LIMIT :edge_probe
    )""")
    return text("WITH " + ",\n".join(parts) + """
        SELECT v.d, v.skipped, n.id, n.node_type, n.external_id, n.label,
               p.failure_class, p.http_status, p.occurrence_count, p.status,
               c.maturity, c.success_count, c.failure_count, c.reuse_count,
               NULL AS target, NULL AS weight, NULL AS evidence, (SELECT more FROM boundary) AS more
        FROM visited v JOIN graph_nodes n ON n.id=v.id
        LEFT JOIN failure_patterns p ON p.graph_node_id=n.id
            AND p.application_id=n.application_id AND p.environment_id=n.environment_id
        LEFT JOIN recovery_cases c ON c.graph_node_id=n.id
            AND c.id=CASE WHEN n.node_type='RECOVERY_CASE'
                AND n.external_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                THEN CAST(n.external_id AS uuid) END
            AND c.application_id=n.application_id AND c.environment_id=n.environment_id
        WHERE n.application_id=:application_id AND n.environment_id=:environment_id
        UNION ALL
        SELECT d, 0, source_node_id, edge_type, NULL, NULL, NULL, NULL, NULL, NULL,
               NULL, NULL, NULL, NULL, target_node_id, weight, evidence_count, false
        FROM links
    """)


def node_data(node_id, kind, external_id, label, depth, pattern, case):
    # Deliberately exclude arbitrary attributes, request context and corrections.
    attributes = {}
    if pattern[0] is not None:
        attributes.update(zip(("failure_class", "http_status", "occurrence_count", "status"), pattern))
    if case[0] is not None:
        attributes.update(zip(("maturity", "success_count", "failure_count", "reuse_count"), case))
    return dict(id=str(node_id), type=kind, external_id=external_id, label=label,
                depth=depth, attributes=attributes)


def finish(nodes, edges, overflow, more, cap, edge_limit, depth, width):
    nodes.sort(key=lambda n: (n["depth"], n["id"]))
    depths = {n["id"]: n["depth"] for n in nodes}
    edges.sort(key=lambda e: (depths[e["source"]], e["source"], e["target"], e["edge_type"]))
    cuts = [d for d, count in overflow.items() if count]
    sizes = Counter(depths.values())
    reasons = []
    if any(sizes[d] == width for d in cuts):
        reasons.append("frontier_limit")
    if cuts and len(nodes) == cap and max(depths.values()) in cuts:
        reasons.append("node_limit")
    if more:
        last = nodes[-1]["depth"]
        cuts.append(last + 1)
        reason = "depth_limit" if last == depth else "node_limit"
        if reason not in reasons:
            reasons.append(reason)
    if len(edges) > edge_limit:
        cuts.append(depths[edges[edge_limit]["source"]])
        reasons.append("edge_limit")
    cursor = next((n["id"] for n in reversed(nodes) if n["depth"] == 1), None)
    return dict(nodes=nodes, edges=edges[:edge_limit], is_truncated=bool(cuts),
                truncated_at_depth=min(cuts, default=None), frontier_overflow_count=sum(overflow.values()),
                truncation_reasons=reasons, next_after=cursor if overflow.get(1) else None,
                level_sizes=list(sizes.values()))


async def postgres_slice(db, scope, root, depth, width, cap, edge_limit, after):
    if not db.info.get("graph_timeout"):
        await db.execute(TIMEOUT)
    rows = await db.execute(traversal_sql(depth, after is not None),
                            dict(**scope, root=root, width=width, cap=cap,
                                 edge_probe=edge_limit + 1, after=after))
    nodes, edges, overflow, more = [], [], {}, False
    for row in rows:
        if row.target is None:
            nodes.append(node_data(row.id, row.node_type, row.external_id, row.label, row.d,
                                   row[6:10], row[10:14]))
            overflow[row.d] = row.skipped
            more = row.more
        else:
            edges.append(dict(source=str(row.id), target=str(row.target), edge_type=row.node_type,
                              weight=row.weight, evidence_count=row.evidence))
    return finish(nodes, edges, overflow, more, cap, edge_limit, depth, width)


async def portable_slice(db, scope, root, depth, width, cap, edge_limit, after):
    """Reference BFS for SQLite. One bounded fetch per level, never per node."""
    ids = select(GraphNode.id).filter_by(**scope)
    if not await db.scalar(ids.where(GraphNode.id == root)):
        return finish([], [], {}, False, cap, edge_limit, depth, width)
    visited, frontier, overflow = {root: 0}, [root], {}
    e = GraphEdge
    for level in range(1, depth + 1):
        budget = min(width, cap - len(visited))
        if not frontier or not budget:
            break
        q = select(e.target_node_id, func.count().over()).filter_by(**scope).where(
            e.source_node_id.in_(frontier), e.target_node_id.not_in(list(visited)),
            e.target_node_id.in_(ids))
        if level == 1 and after:
            q = q.where(e.target_node_id > after)
        rows = (await db.execute(q.group_by(e.target_node_id).order_by(e.target_node_id).limit(budget))).all()
        frontier = [r[0] for r in rows]
        overflow[level] = rows[0][1] - len(rows) if rows else 0
        visited.update(dict.fromkeys(frontier, level))
    more = bool(frontier and await db.scalar(select(e.id).filter_by(**scope).where(
        e.source_node_id.in_(frontier), e.target_node_id.not_in(list(visited)),
        e.target_node_id.in_(ids)).limit(1)))
    keys = list(visited)
    patterns = {p.graph_node_id: p for p in await db.scalars(
        select(FailurePattern).filter_by(**scope).where(FailurePattern.graph_node_id.in_(keys)))}
    cases = {(c.graph_node_id, str(c.id)): c for c in await db.scalars(
        select(RecoveryCase).filter_by(**scope).where(RecoveryCase.graph_node_id.in_(keys)))}
    nodes = []
    for n in await db.scalars(select(GraphNode).filter_by(**scope).where(GraphNode.id.in_(keys))):
        p = patterns.get(n.id)
        c = cases.get((n.id, n.external_id)) if n.node_type == "RECOVERY_CASE" else None
        nodes.append(node_data(n.id, n.node_type, n.external_id, n.label, visited[n.id],
                               (p.failure_class, p.http_status, p.occurrence_count, p.status) if p else (None,),
                               (c.maturity, c.success_count, c.failure_count, c.reuse_count) if c else (None,)))
    order = case(visited, value=e.source_node_id)
    links = await db.scalars(select(e).filter_by(**scope).where(
        e.source_node_id.in_(keys), e.target_node_id.in_(keys)).order_by(
            order, e.source_node_id, e.target_node_id, e.edge_type).limit(edge_limit + 1))
    edges = [dict(source=str(l.source_node_id), target=str(l.target_node_id), edge_type=l.edge_type,
                  weight=l.weight, evidence_count=l.evidence_count) for l in links]
    return finish(nodes, edges, overflow, more, cap, edge_limit, depth, width)
