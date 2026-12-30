# SCAP 2.0: FINAL ARCHITECTURE BLUEPRINT
## Adaptive Graph Intelligence & Self-Hosted API Visualization Platform

**Document Version:** 2.0.0-FINAL-BLUEPRINT
**Status:** PROPOSED — PENDING ARCHITECTURAL APPROVAL GATE
**Target repository** — [SCAB](https://github.com/AtharvK-creator/Self-Correcting-Api-Broker)
**Base Branch:** `perf/graph-optimization-audit`
**Author:** Principal Software Architect, Database Performance Engineer & Security Auditor

---

## 1. Executive Summary & Core Product Statement

> **"SCAP is a self-hosted, application-specific API intelligence and automated recovery platform that continuously learns from API failures, discovers relationships between recurring problems, preserves verified recovery knowledge, and presents this intelligence through an interactive visual graph."**

SCAP 2.0 transforms SCAP from a proxy-recovery tool into an enterprise-grade API Visual Intelligence Command Center. It does not replace the existing working backend or evaluation engine, nor does it migrate prematurely to external graph databases like Neo4j. Instead, it expands the existing PostgreSQL + pgvector + NetworkX foundation with rigorous resource bounds, multi-environment tenancy, untrusted import safeguards, and an interactive, dashboard-first graph explorer.

### Three Non-Negotiable Directives
1. **Separation of Concerns:** Individual failure events, reusable failure patterns, and verified recovery cases are fundamentally distinct concepts stored in separate models. No permanent graph node is ever generated per individual failure occurrence.
2. **Truly Bounded Exploration:** The entire graph is never loaded into memory or the browser. Graph traversal enforces strict frontier bounds, visited node caps, and progressive slice loading.
3. **Evidence-Gated Infrastructure:** PostgreSQL + pgvector remains the authoritative system of record. Neo4j and external caching layers (e.g., Redis) will not be introduced unless empirical benchmark evidence on real customer workloads proves that PostgreSQL cannot satisfy validated operational requirements.

---

## 2. Corrected Architecture Diagrams

### 2.1 High-Level Deployment & Data Flow

```
                      CUSTOMER PRIVATE PERIMETER (VPC / On-Prem)
┌──────────────────────────────────────────────────────────────────────────────────┐
│                                                                                  │
│   CUSTOMER APPLICATIONS                                    CUSTOMER DEVELOPERS   │
│   ┌────────────────────┐                                  ┌───────────────────┐  │
│   │ Node.js / Python   │                                  │ Web Browser       │  │
│   │ Go / Java Services │                                  │ (SRE / DevOps)    │  │
│   └─────────┬──────────┘                                  └─────────┬─────────┘  │
│             │ HTTP Ingestion / SDK                                  │ HTTPS      │
│             ▼                                                       ▼            │
│   ┌───────────────────────────────────────────────────────────────────────────┐  │
│   │                    SCAP 2.0 SELF-HOSTED SERVER                            │  │
│   │                                                                           │  │
│   │  ┌────────────────────────┐                   ┌────────────────────────┐  │  │
│   │  │ Next.js 15 Dashboard   │◄─────────────────►│ FastAPI Core Backend   │  │  │
│   │  │ - Problem Graph Canvas │   REST API (JWT)  │ - Ingestion Broker     │  │  │
│   │  │ - Execution Flow View  │                   │ - Failure Classifier   │  │  │
│   │  │ - Correction Explorer  │                   │ - Bounded BFS Engine   │  │  │
│   │  │ - Spec Importer Wizard │                   │ - Recovery Pipeline    │  │  │
│   │  └────────────────────────┘                   └───────────┬────────────┘  │  │
│   │                                                           │               │  │
│   │                                                           ▼               │  │
│   │  ┌─────────────────────────────────────────────────────────────────────┐  │  │
│   │  │                   PostgreSQL 16 + pgvector                          │  │  │
│   │  │  - Relational Schemas (APIs, Endpoints, Events, Audit Log)          │  │  │
│   │  │  - Graph Entities & Topologies (Scoped Nodes, Edges, Provenance)    │  │  │
│   │  │  - Semantic Vectors (pgvector Cosine Search <=> 64-dim / 384-dim)   │  │  │
│   │  │  - Defense-in-Depth Row-Level Security (RLS)                        │  │  │
│   │  └─────────────────────────────────────────────────────────────────────┘  │  │
│   └───────────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Hierarchical Graph Topology & Node/Edge Semantics

```
LEVEL 1: APPLICATION OVERVIEW
   [ Application: E-Commerce ] ────(CONTAINS_API)───> [ API: Orders API ]
                                                              │
LEVEL 2: ENDPOINT TOPOLOGY                                    │ (HAS_ENDPOINT)
                                                              ▼
                                                    [ Endpoint: POST /pay ]
                                                              │
LEVEL 3: NORMALIZED FAILURE PATTERNS                          │ (AFFECTS)
                                                              ▼
                 ┌─────────────────────────── [ Pattern: 422 Missing Currency ]
                 │                                            │
                 │ (SAME_ROOT_CAUSE)                          │ (RESOLVED_BY)
                 ▼                                            ▼
   [ Pattern: 422 Missing Currency ]                [ Recovery Case: Set USD ]
     Endpoint: POST /checkout/order                   - Maturity: VALIDATED
                                                      - Success Rate: 98.4%
                                                      - Policy: AUTO_ELIGIBLE
                                                              │
LEVEL 4: AUDITED EVENT EVIDENCE                               │ (VERIFIED_BY)
                                                              ▼
                                                    [ Event History Log ]
                                                    - Correlation: 8b1404f1
                                                    - Raw Timestamp: 09:12:04
                                                    - Upstream Latency: 42ms
```

---

## 3. Truly Bounded Graph Traversal Strategy

### 3.1 Failure Modes of the Naive Recursive CTE
In the earlier assessment, it was assumed that `max_depth = 3`, `max_nodes = 250`, cycle detection (`NOT e.target_node_id = ANY(b.path)`), and an outer `LIMIT` in a CTE wrapper guaranteed bounded intermediate expansion. **This is formally incorrect.**

In standard PostgreSQL SQL, a recursive query takes the form:
```sql
WITH RECURSIVE bfs AS (
    SELECT ... (anchor)
    UNION
    SELECT ... FROM graph_edges e JOIN bfs b ON e.source_node_id = b.node_id
    WHERE b.depth < :max_depth AND NOT (e.target_node_id = ANY(b.path))
)
SELECT * FROM bfs LIMIT :max_nodes;
```
Because PostgreSQL does not support `LIMIT` inside the recursive union term (`ERROR: 0A000: LIMIT in a recursive query is not implemented`), PostgreSQL computes the **entire intermediate frontier** up to `max_depth` before applying the outer `LIMIT`.

In an adversarial or dense graph:
- If a root node has 1,000 outgoing edges, and each child has 1,000 edges, at depth 2 PostgreSQL expands $1,000 \times 1,000 = 1,000,000$ intermediate rows in working memory (`work_mem`), spilling to disk and exhausting database CPU, regardless of whether the final query asks for `LIMIT 50`.

### 3.2 Bounded Traversal Contract
SCAP 2.0 introduces an explicit, deterministic **Level-by-Level Bounded BFS Traversal Contract**.

#### Invariants Enforced:
1. **Strict Frontier Cap ($M$):** At each breadth level $d$, at most $M$ candidate nodes are selected for expansion, ordered deterministically by `(min_depth ASC, node_id ASC)`. Any excess nodes beyond $M$ are discarded from the expansion queue.
2. **Cumulative Visited Cap ($K$):** Traversal terminates immediately when cumulative unique visited nodes reach $K$ ($K \le 250$).
3. **Maximum Edges Returned ($E_{max}$):** The total edges returned in a single query is capped at $E_{max} = 500$.
4. **Deterministic Tie-Breaking:** All ordering mandates a secondary sort on `node_id ASC`.
5. **Deterministic Truncation Metadata:** The API response explicitly states whether the neighborhood was truncated:
   ```json
   {
     "nodes": [...],
     "edges": [...],
     "is_truncated": true,
     "truncated_at_depth": 2,
     "frontier_overflow_count": 42
   }
   ```
6. **Query Statement Timeout:** Traversal queries execute with `SET LOCAL statement_timeout = '2000ms'`.

### 3.3 Traversal Implementation: Windowed CTE vs. Iterative Breadth Expansion
To enforce this without relying on procedural PL/pgSQL functions, SCAP 2.0 implements traversal using a **Windowed Level-Bounded CTE** on PostgreSQL:

```sql
WITH RECURSIVE
-- Step 0: Scope anchor to application and environment
anchor AS (
    SELECT
        id AS node_id,
        0 AS depth,
        ARRAY[id] AS path,
        1 AS rank_in_frontier
    FROM graph_nodes
    WHERE id = CAST(:root_id AS uuid)
      AND application_id = CAST(:application_id AS uuid)
),
bounded_bfs AS (
    SELECT node_id, depth, path, rank_in_frontier
    FROM anchor

    UNION ALL

    -- Step 1: Expand exactly 1 level with strict ROW_NUMBER() frontier bounding
    SELECT child.node_id, child.depth, child.path, child.rank_in_frontier
    FROM (
        SELECT
            e.target_node_id AS node_id,
            b.depth + 1 AS depth,
            b.path || e.target_node_id AS path,
            ROW_NUMBER() OVER (
                PARTITION BY b.depth + 1
                ORDER BY e.weight DESC, e.target_node_id ASC
            ) AS rank_in_frontier
        FROM graph_edges e
        JOIN bounded_bfs b ON e.source_node_id = b.node_id
        WHERE b.depth < :max_depth
          AND b.rank_in_frontier <= :max_frontier_per_level  -- e.g. 25 nodes max per level
          AND NOT (e.target_node_id = ANY(b.path))
          AND e.application_id = CAST(:application_id AS uuid)
    ) child
    WHERE child.rank_in_frontier <= :max_frontier_per_level
),
scoped_nodes AS (
    SELECT node_id, MIN(depth) AS min_depth
    FROM bounded_bfs
    GROUP BY node_id
    ORDER BY min_depth ASC, node_id ASC
    LIMIT :max_cumulative_nodes  -- e.g. 50 nodes max total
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
WHERE ge.source_node_id IN (SELECT node_id FROM scoped_nodes)
  AND ge.target_node_id IN (SELECT node_id FROM scoped_nodes)
  AND ge.application_id = CAST(:application_id AS uuid)
LIMIT :max_edges_returned;
```

**Semantics Statement:** This bounded query differs from standard unbounded BFS by pruning low-weight/overflow sibling branches at depth $d$ before recursing into depth $d+1$. This guarantees mathematically that intermediate row generation cannot exceed:
$$\text{Max Rows} \le 1 + (\text{max\_depth} \times \text{max\_frontier\_per\_level})$$
For `max_depth = 3` and `max_frontier_per_level = 25`, intermediate generation is strictly bounded to $\le 76$ rows, completely eliminating intermediate explosion risk.

---

## 4. Application Isolation and Graph Integrity

### 4.1 Deployment Tenancy Model
SCAP is a **self-hosted single-customer platform**. It is designed to be deployed on customer-controlled infrastructure (VPC, private cloud, or bare metal).

Within a customer deployment, SCAP provides **logical multi-application isolation** and **environment partitioning**:
- `application_id`: Identifies the business application or service suite (e.g., "Billing Platform", "Storefront").
- `environment_id`: Scopes the execution environment (`development`, `staging`, `production`, and `legacy_unclassified`).

### 4.2 Cross-Application Integrity Invariants
1. **Application Boundary Constraint:** No graph edge may connect nodes belonging to different applications.
2. **Trigger-Enforced Edge Validation:** A database trigger enforces that `GraphEdge.source_node.application_id == GraphEdge.target_node.application_id`.
3. **Scoped Vector Searches:** Vector similarity searches strictly enforce `WHERE graph_nodes.application_id = :application_id`.
4. **Defense-in-Depth via Row-Level Security (RLS):**
   ```sql
   ALTER TABLE graph_nodes ENABLE ROW LEVEL SECURITY;
   ALTER TABLE graph_edges ENABLE ROW LEVEL SECURITY;
   ALTER TABLE failure_patterns ENABLE ROW LEVEL SECURITY;
   ALTER TABLE failure_events ENABLE ROW LEVEL SECURITY;

   CREATE POLICY app_isolation_nodes ON graph_nodes
       FOR ALL
       USING (application_id = NULLIF(current_setting('scap.current_app_id', true), '')::uuid);
   ```

---

## 5. Failure Pattern Fingerprinting and Lifecycle

### 5.1 Distinguishing Patterns from Root Causes
Two endpoints can produce HTTP 401 errors from the same root problem (e.g., an expired OAuth signing certificate).
- In SCAP 2.0, **they remain separate `FailurePattern` entities** because their operational contexts, schemas, and impact blast radiuses differ.
- The shared cause is represented as an explicit graph relationship:
  `Pattern(Endpoint A) ──(SAME_ROOT_CAUSE)──> Pattern(Endpoint B)` or through a common `RootCause` cluster node.

```
┌─────────────────────────────────┐           ┌─────────────────────────────────┐
│ FailurePattern: Orders /pay     │           │ FailurePattern: Subscriptions   │
│ - Endpoint: POST /api/v1/pay    │           │ - Endpoint: POST /api/v1/renew  │
│ - Status: 401 Unauthorized      │           │ - Status: 401 Unauthorized      │
└────────────────┬────────────────┘           └────────────────┬────────────────┘
                 │                                             │
                 │              (SAME_ROOT_CAUSE)              │
                 └─────────────────────────────────────────────┘
                                       │
                                       ▼
                       [ RootCause: JWT Expiration ]
                       [ Action: Refresh Auth Token ]
```

### 5.2 Deterministic Fingerprint Formula
A `FailurePattern` fingerprint is computed deterministically using SHA-256 over stable structural components (excluding variable runtime values such as timestamps, IP addresses, trace IDs, and user IDs):

$$\text{Fingerprint} = \text{SHA256}\left(\begin{array}{l}
\text{application\_id} \parallel \text{environment\_id} \parallel \text{api\_id} \parallel \text{endpoint\_path} \parallel \\
\text{http\_method} \parallel \text{failure\_class} \parallel \text{http\_status} \parallel \\
\text{sorted\_error\_keys} \parallel \text{normalized\_param\_structure}
\end{array}\right)$$

### 5.3 Concurrency & Atomic Upsert Semantics
To prevent duplicate pattern creation under high-concurrency failure storms:
1. `failure_patterns` defines a compound unique constraint: `UNIQUE (application_id, environment_id, fingerprint)`.
2. Upserts are executed atomically:
   ```sql
   INSERT INTO failure_patterns (
       id, application_id, environment_id, api_id, endpoint_id,
       fingerprint, failure_class, http_status, occurrence_count,
       first_seen_at, last_seen_at
   ) VALUES (
       :id, :app_id, :env_id, :api_id, :ep_id,
       :fingerprint, :failure_class, :http_status, 1,
       now(), now()
   )
   ON CONFLICT (application_id, environment_id, fingerprint)
   DO UPDATE SET
       occurrence_count = failure_patterns.occurrence_count + 1,
       last_seen_at = now()
   RETURNING id, occurrence_count;
   ```

### 5.4 Pattern Merging, Splitting, and Environment Promotion
- **Pattern Merging:** If an operator determines two patterns represent the same structural defect, an administrative merge endpoint marks one pattern as `MERGED` and creates a `MERGED_INTO` edge. The target pattern adopts historical statistics.
- **Pattern Splitting:** If classification rules are refined, newly arriving events receive the new fingerprint; historical events retain their original linkage.
- **Environment Promotion:** A verified `RecoveryCase` developed in `development` or `staging` can be promoted to `production` via an audit-logged administrative action:
  - Validates that the target production endpoint schema matches the staging schema.
  - Generates an approval request before activating `AUTO_ELIGIBLE` status in production.

---

## 6. Safe Database Migration Plan (Migration `0002`)

### 6.1 Multi-Stage Non-Destructive Rollout Strategy
The migration must never destroy data, drop columns, or assign arbitrary production ownership to existing unclassified records.

```
STAGE 1: ADD TABLES & NULLABLE COLUMNS
├── Create applications & environments tables
├── Create legacy_unclassified environment
├── Create failure_patterns & api_spec_imports
└── Add nullable application_id & environment_id to all 12 operational tables

STAGE 2: DATA BACKFILL & CLASSIFICATION
├── Existing records with known ownership -> Assigned to Default Application
└── Existing historical records with ambiguous origins -> Assigned to legacy_unclassified

STAGE 3: INTEGRITY VALIDATION
├── Verify zero orphaned edges
├── Verify zero foreign key violations
└── Run validation script (backend/scripts/validate_v2_migration.py)

STAGE 4: ENFORCE CONSTRAINTS
├── Apply NOT NULL on application_id and environment_id
├── Apply compound unique indexes and foreign keys
└── Activate trigger preventing cross-application edges
```

### 6.2 Affected Tables Table

| Table Name | Changes in Migration 0002 | Backfill Target |
| :--- | :--- | :--- |
| `applications` | **New Table:** Stores isolated customer application domains. | Default Application created (`id = '00000000-0000-0000-0000-000000000001'`). |
| `environments` | **New Table:** Stores `development`, `staging`, `production`, `legacy_unclassified`. | 4 standard environments created per application. |
| `failure_patterns`| **New Table:** Stores deduplicated problem definitions. | Populated from existing `REQUEST_CONTEXT` graph nodes. |
| `api_spec_imports`| **New Table:** Stores audit logs of imported OpenAPI/Postman specs. | Empty upon migration. |
| `apis` | Add `application_id`, `environment_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `api_endpoints` | Inherits `api.application_id`. | Foreign key cascade. |
| `request_events` | Add `application_id`, `environment_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `failure_events` | Add `application_id`, `environment_id`, `failure_pattern_id`. | Linked to migrated `failure_patterns`. |
| `graph_nodes` | Add `application_id`, `environment_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `graph_edges` | Add `application_id`, `evidence_count`, `confidence`, `verification_status`. | Backfilled from source node's `application_id`. |
| `embedding_records`| Add `application_id`. | Backfilled from associated `graph_node`. |
| `recovery_cases` | Add `application_id`, `environment_id`, `failure_pattern_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `recovery_attempts`| Add `application_id`, `environment_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `correction_candidates`| Add `application_id`. | Backfilled from recovery case. |
| `audit_events` | Add `application_id`, `environment_id`. | Backfilled to Default Application / `legacy_unclassified`. |
| `evaluation_runs` | Add `application_id`. | Backfilled to Default Application. |

### 6.3 Backup and Rollback Procedures
- **Pre-Migration Backup:**
  ```bash
  pg_dump -U broker -d broker_db -F c -b -v -f /backups/pre_scap_v2_$(date +%Y%m%d_%H%M%S).dump
  ```
- **Rollback Script (`alembic downgrade -1`):**
  - Drops constraints and foreign keys first.
  - Drops added columns (`application_id`, `environment_id`, etc.).
  - Drops new tables (`failure_patterns`, `api_spec_imports`, `environments`, `applications`).
  - Leaves pre-existing rows and columns 100% intact.

---

## 7. Import Security for OpenAPI and Postman

Customer-provided specifications are untrusted inputs. They can contain malicious payloads, recursive entity bombs, credential leaks, or SSRF pivot targets.

### 7.1 Import Pipeline Invariants
1. **File Size Limit:** Hard cap of 5 MB per specification file.
2. **Safe YAML & JSON Parsing:**
   - Strict use of `yaml.safe_load()` in Python (disables custom object instantiations).
   - Maximum parsing depth: 20 nested levels.
3. **Circular Reference Detection:** Parser tracks visited `$ref` schemas; cycles raise a structured `422 Unprocessable Entity` with exact reference path.
4. **Secret Scanning & Redaction:** Regex scanning for embedded secrets (`Authorization`, `api_key`, `Bearer [A-Za-z0-9_-]+`, private keys) prior to database persistence. Matches are redacted with `[REDACTED_IMPORT_SECRET]`.
5. **No Automatic Execution:** Importing an API registers endpoints in the catalog only. It **never** triggers network requests to URLs defined in the spec.
6. **SSRF Controls Preserved:** When requests are later executed through the broker, target hosts must pass the existing RFC-1918 private IP check in `app/broker/upstream.py`.

---

## 8. Embedding Lifecycle & Node2Vec Management

### 8.1 Avoidance of Full-Graph Recomputation
Computing Node2Vec random walks across an entire graph on every failure is computationally infeasible ($O(|V| \times \text{walks} \times \text{walk\_length})$).

### 8.2 Incremental & Scheduled Embedding Lifecycle
1. **Event-Driven Asynchronous Marking:** When a new `FailurePattern` or `RecoveryCase` is created, it is marked with `embedding_status = 'STALE'`.
2. **Localized Subgraph Random Walks:** Instead of running Node2Vec globally, SCAP generates random walks restricted to the 2-hop neighborhood of modified nodes.
3. **Scheduled Batch Consolidation:** A background cron job runs off-peak (e.g., hourly) to re-align vector spaces across newly established clusters.
4. **Metadata Tracking:** Each embedding record in `embedding_records` stores:
   - `model_name` (e.g., `node2vec-v1-scap`, `text-embedding-3-small`)
   - `dimension` (e.g., 64)
   - `generated_at` (timestamp)
   - `is_stale` (boolean)
5. **Deterministic Fallback:** If an embedding is missing or stale, SCAP's recovery engine falls back to exact fingerprint matching and deterministic structural rules. Recovery safety is never compromised by embedding availability.

---

## 9. Performance & Scalability Test Plan

### 9.1 Correction of Previous Performance Metrics
The previously reported 2.65 ms timing represented raw SQL query execution inside PostgreSQL for a small 450-edge synthetic graph. It did not reflect end-to-end performance under complex topologies.

SCAP 2.0 benchmarks measure each phase independently:
- $T_{sql\_exec}$: Database query execution time inside PostgreSQL.
- $T_{fetch}$: Binary wire protocol streaming time to backend.
- $T_{build}$: Python NetworkX / JSON graph deserialization time.
- $T_{e2e}$: Total wall-clock latency from request arrival to client response.
- $M_{rows}$: Count of intermediate rows examined vs returned.
- $M_{ram}$: Memory delta in backend process and database buffers.

### 9.2 Benchmark Topologies

```
TOPOLOGY A: HIGH FAN-OUT (1:1000)
Root node with 1,000 outgoing endpoint and error edges.
Evaluates frontier pruning and intermediate row bounding.

TOPOLOGY B: DENSE CYCLIC MESH
100 nodes with 2,500 interconnected cyclic edges.
Evaluates cycle breaking and path array memory overhead.

TOPOLOGY C: DEEP MULTI-PATH DAG
Diamond DAG with 10 parallel paths converging at depth 4.
Evaluates duplicate path suppression and deterministic tie-breaking.

TOPOLOGY D: LARGE-SCALE REALISTIC TOPOLOGY
10,000 nodes, 50,000 edges, 100,000 failure events.
Evaluates query latency at enterprise baseline scale.
```

---

## 10. Dashboard Architecture & API Contracts

### 10.1 UI Component Architecture

```
┌────────────────────────────────────────────────────────────────────────┐
│ AppLayout (Global Navigation, App Switcher, Env Selector, User RBAC)   │
├────────────────────────────────────────────────────────────────────────┤
│ Dashboard Page (Stats Bar, Problem Graph Canvas, Node Inspector Drawer) │
│                                                                        │
│   ┌───────────────────────────────────┐  ┌──────────────────────────┐  │
│   │ GraphCanvasComponent              │  │ NodeInspectorDrawer      │  │
│   │ - Cytoscape.js / WebGL engine     │  │ - Entity Metadata        │  │
│   │ - Force-directed layout           │  │ - Occurrence Histogram   │  │
│   │ - Level-by-level progressive exp. │  │ - Linked Recovery Cases  │  │
│   │ - Truncation indicator badge      │  │ - Recent Execution Traces│  │
│   └───────────────────────────────────┘  └──────────────────────────┘  │
│                                                                        │
│   ┌──────────────────────────────────────────────────────────────────┐  │
│   │ ExecutionFlowModal (Step-by-step trace & latency timeline)       │  │
│   └──────────────────────────────────────────────────────────────────┘  │
│   ┌──────────────────────────────────────────────────────────────────┐  │
│   │ SpecImportWizard (Drag & drop OpenAPI/Postman with validation)   │  │
│   └──────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────┘
```

### 10.2 Additive REST API Specifications

#### `GET /api/v1/graph/overview`
- **Query Params:** `application_id` (UUID), `environment_id` (UUID)
- **Response:**
  ```json
  {
    "application_id": "00000000-0000-0000-0000-00000001",
    "environment": "production",
    "total_apis": 12,
    "total_endpoints": 64,
    "total_patterns": 38,
    "clusters": [
      {
        "failure_class": "SCHEMA_MISMATCH",
        "pattern_count": 14,
        "event_count_24h": 320,
        "primary_apis": ["Orders API", "Billing API"]
      }
    ]
  }
  ```

#### `GET /api/v1/graph/neighborhood/{node_id}`
- **Query Params:** `application_id` (UUID), `max_depth` (int, 1-3), `max_frontier` (int, 5-50), `max_nodes` (int, 10-100)
- **Response:**
  ```json
  {
    "root_id": "8b1404f1-e9c6-446d-8d6b-230531d1747c",
    "nodes": [
      {
        "id": "8b1404f1-e9c6-446d-8d6b-230531d1747c",
        "type": "FAILURE_PATTERN",
        "label": "422 Missing Currency",
        "depth": 0,
        "attributes": {
          "failure_class": "SCHEMA_MISMATCH",
          "http_status": 422,
          "occurrence_count": 842
        }
      }
    ],
    "edges": [
      {
        "source": "8b1404f1-e9c6-446d-8d6b-230531d1747c",
        "target": "3b58f548-9afc-4d35-a979-3ae506279666",
        "edge_type": "RESOLVED_BY",
        "weight": 0.98,
        "evidence_count": 142
      }
    ],
    "is_truncated": false,
    "truncated_at_depth": null,
    "execution_time_ms": 2.45
  }
  ```

#### `POST /api/v1/integrations/import/openapi`
- **Body:** `multipart/form-data` with `file`, `application_id`, `environment_id`
- **Validation:** 5 MB limit, circular ref check, secret scan, dry-run schema parse.
- **Response:**
  ```json
  {
    "import_id": "6a3f9102-11ef-42ac-8910-12891901a88b",
    "api_name": "Payment Gateway API",
    "endpoints_discovered": 18,
    "schemas_parsed": 24,
    "warnings": [],
    "status": "COMPLETED"
  }
  ```

---

## 11. Implementation Tickets & Acceptance Criteria

### Phase 0: Architecture Corrections & Approval (CURRENT)
- **TICKET-200:** Formal approval of `SCAP_2.0_FINAL_ARCHITECTURE_BLUEPRINT.md`.

### Phase 1: Failure Event, Pattern & Recovery-Case Data Model
- **TICKET-201:** Author Alembic migration `0002_scap_v2_intelligence.py` with multi-stage backfill and safe rollback.
- **TICKET-202:** Implement `FailurePattern` entity and atomic upsert repository.
- **TICKET-203:** Decouple `FailureEvent` persistence from graph node creation.
- *Acceptance Criteria:* 10,000 identical failure events produce exactly 1 `FailurePattern` and 1 `GraphNode`. Zero data lost from historical tables. Full existing test suite (112 tests) passes.

### Phase 2: Deduplication and Graph Integrity
- **TICKET-204:** Implement database trigger and repository checks preventing cross-application edges.
- **TICKET-205:** Implement pattern merging and splitting services with audit logging.
- *Acceptance Criteria:* Unit tests prove cross-application edge creation fails with an integrity error.

### Phase 3: Application / Environment Isolation and Security
- **TICKET-206:** Implement application/environment scoping middleware on all FastAPI routes.
- **TICKET-207:** Add negative tests attempting cross-application vector search and graph retrieval.
- *Acceptance Criteria:* Querying Application B's pattern using Application A's authentication returns 404 / empty set.

### Phase 4: Bounded Graph Intelligence & Retrieval APIs
- **TICKET-208:** Implement windowed level-bounded BFS query in `GraphService`.
- **TICKET-209:** Expose `GET /api/v1/graph/overview` and `GET /api/v1/graph/neighborhood/{node_id}`.
- *Acceptance Criteria:* High-fan-out benchmark proves intermediate rows do not exceed $(\text{depth} \times \text{max\_frontier})$. Latency P95 $< 10\text{ ms}$.

### Phase 5: Import and Integration
- **TICKET-210:** Implement safe OpenAPI 3.x and Postman 2.1 parser with secret scanning and circular reference protection.
- **TICKET-211:** Expose import endpoints with audit recording in `api_spec_imports`.
- *Acceptance Criteria:* Importing a circular schema returns structured 422 without server hang. Embedded tokens are automatically redacted.

### Phase 6: Graph Dashboard, Execution Flows & History
- **TICKET-212:** Integrate Cytoscape.js canvas in Next.js frontend with zoom, pan, and progressive expansion.
- **TICKET-213:** Build Node Inspector Drawer and Execution Flow visualizer modal.
- *Acceptance Criteria:* Frontend renders 100 nodes smoothly at 60 FPS. Neighborhood expansion loads next frontier incrementally.

### Phase 7: Scale, Performance & Operational Validation
- **TICKET-214:** Execute synthetic scalability benchmark across 1k, 10k, and 100k nodes.
- **TICKET-215:** Validate full lifecycle on real sample app: Import $\to$ Observe $\to$ Fail $\to$ Connect $\to$ Recover $\to$ Visualize.
- *Acceptance Criteria:* Complete operational audit report confirming zero regressions and documented performance boundaries.

---

## 12. Architectural Decisions Requiring Human Approval

Before proceeding to **Phase 1**, the following architectural decisions require explicit user confirmation:

1. **Windowed Level-Bounded BFS Pruning Semantics:**
   Do you approve the Windowed Level-Bounded BFS algorithm (which deterministically prunes candidate nodes beyond the top $M$ at each hop by edge weight and node ID) as the standard graph exploration contract, replacing naive recursive expansion?
2. **Migration Backfill Strategy for Unclassified Records:**
   Do you approve creating a dedicated `legacy_unclassified` environment record under the default application to host all pre-existing records whose original environment cannot be verified, rather than retroactively assuming they belong to `production`?
3. **Failure Pattern Granularity:**
   Do you confirm that separate endpoints failing with the same HTTP error and signature (e.g. 401 on `/pay` vs 401 on `/renew`) must be stored as separate endpoint-specific `FailurePattern` records linked via `SAME_ROOT_CAUSE`, rather than coalesced into a single global pattern?
4. **Interactive Graph UI Library Selection:**
   For Phase 6, do you approve using **Cytoscape.js** (headless layout with custom React canvas bindings) as the client-side visualization engine for its superior performance under 1,000+ graph elements and native compound node support?
