# Self-Correcting API Broker — End-to-End Workflow Structure

This document provides a comprehensive blueprint of the end-to-end workflow architecture, lifecycle states, deterministic recovery pipelines, LLM fallback escalation, three-tier safety enforcement, and knowledge memory feedback loops.

---

## 1. System High-Level Topology

```mermaid
flowchart TD
    Client([Client / Application]) -->|1. Incoming HTTP Request| BrokerAPI[API Gateway / Broker API]
    BrokerAPI -->|2. Sanitize & Redact| Normalizer[Request Normalizer]
    Normalizer -->|3. Validate Host & Idempotency| PrePolicy[Pre-Execution Policy]
    PrePolicy -->|4. Primary Execution| UpstreamEngine[Upstream Execution Engine]

    UpstreamEngine -->|200 OK / Success| SuccessOutcome[Success Response to Client]
    UpstreamEngine -->|4xx/5xx/Timeout| FailureClassifier[Failure Classifier]

    subgraph Self_Correction_Core ["Self-Correction & Recovery Subsystem"]
        FailureClassifier -->|Normalized Failure Event| ContextBuilder[Context Builder]
        ContextBuilder -->|Context Vector / Topology| GraphStore[(Contextual Graph & pgvector)]
        GraphStore -->|Neighborhood Retrieval| DeterministicEngine[Deterministic Recovery Engine]

        DeterministicEngine -->|Candidates + Confidence| ConfidenceGate{Confidence Gate<br/>Score >= 0.65?}

        ConfidenceGate -->|Sufficient: High Confidence| CandidatePool[Candidate Pool]
        ConfidenceGate -->|Insufficient: Low Confidence| LLMFallback[LLM Fallback Engine<br/>Gemini 3.5 / Groq]
        LLMFallback -->|Structured Candidates Only| CandidatePool

        CandidatePool --> CandidateRanker[Candidate Ranker & Scorer]
        CandidateRanker --> PolicyEngine{Policy Tier Engine}

        PolicyEngine -->|AUTO_ELIGIBLE| SafetyValidator{Deterministic Safety Validator}
        PolicyEngine -->|APPROVAL_REQUIRED| HumanReview[Human Approval Queue]
        PolicyEngine -->|NEVER_AUTOMATIC| AuditReject[Fail Closed & Audit Log]

        HumanReview -->|Approved| SafetyValidator
        HumanReview -->|Rejected| AuditReject

        SafetyValidator -->|Passed Fail-Closed Checks| CorrectedExecution[Upstream Attempt #2<br/>Max 2 Executions]
        SafetyValidator -->|Failed Policy/SSRF/Secrets| AuditReject
    end

    CorrectedExecution -->|Success| RecoveryMemory[(Recovery Memory System)]
    CorrectedExecution -->|Failure: Terminal| AuditReject

    RecoveryMemory -->|Promote Knowledge State| GraphStore
    RecoveryMemory -->|200 OK Corrected Result| SuccessOutcome
    AuditReject -->|Terminal Failure Context| ErrorResponse[Terminal Error Response to Client]
```

---

## 2. Detailed Step-by-Step Execution Workflow

### Stage 1: Request Ingestion & Normalization
1. **Entry Point (`POST /api/v1/broker/execute`)**:
   - Accepts incoming requests with target endpoint, HTTP method, headers, query parameters, and payload body.
2. **Request Normalizer (`app.broker.normalizer`)**:
   - Strips sensitive authentication headers (`Authorization`, `X-Api-Key`, `Cookie`) and redacts password/secret fields from parameters.
   - Computes canonical `schema_signature` for request structure matching.
   - Extracts or generates `idempotency_key` and creates unique `correlation_id` (traceable throughout the lifecycle).
3. **Pre-Execution Policy**:
   - Verifies target destination against the registered API host directory.
   - Blocks private IP ranges, loopback addresses (`127.0.0.1`, `localhost`, `10.0.0.0/8`, `192.168.0.0/16`), and unapproved hostnames (SSRF prevention).

### Stage 2: Initial Upstream Execution (Attempt 1)
1. **HTTPX Dispatcher (`app.broker.upstream`)**:
   - Transmits request with strict timeouts (default 10.0s connect/read), redirect restrictions (max 3, same-host only), and exponential backoff retry budget.
2. **Path A — HTTP 2xx**:
   - Returns successful response immediately to caller.
3. **Path B — Upstream Failure (4xx, 5xx, 429, Timeout, Connection Error)**:
   - Captures status code, response body, latency, and error headers without leaking internal credentials.
   - Initiates the Self-Correction Subsystem.

### Stage 3: Failure Classification & Context Building
1. **Deterministic Classifier (`app.failures.classifier`)**:
   - Categorizes failure into normalized enum:
     - `RATE_LIMIT` (429)
     - `UNKNOWN_PARAMETER` (422 with unexpected field in error payload)
     - `SCHEMA_MISMATCH` (422 type discrepancy, e.g. string instead of int)
     - `ENDPOINT_NOT_FOUND` / `VERSION_MISMATCH` (404)
     - `AUTHENTICATION_FAILURE` (401)
     - `AUTHORIZATION_FAILURE` (403)
     - `UPSTREAM_5XX` (500, 502, 503, 504)
     - `TIMEOUT_ERROR` / `CONNECTION_ERROR`
2. **Context Builder (`app.context.builder`)**:
   - Assembles clean `FailureContext`: endpoint ID, HTTP method, parameter diff, error summary, and canonical signature.
   - Strips any residual tokens or secrets.

### Stage 4: Contextual Graph & Neighborhood Retrieval
1. **Relational Knowledge Graph (`app.graph`)**:
   - Graph entities stored in PostgreSQL: `API`, `ENDPOINT`, `VERSION`, `PARAMETER`, `ERROR_SIGNATURE`, `RECOVERY_CASE`, `CORRECTION`.
   - Traversal uses a single-roundtrip cycle-safe PostgreSQL Recursive CTE for sub-2ms multi-hop neighborhood extraction into NetworkX.
2. **pgvector & Embedding Search (`app.embeddings`)**:
   - Embeds request and error signatures using Node2Vec vector embeddings.
   - Performs cosine similarity search across historical recovery cases to retrieve the top-K nearest graph neighbors.

### Stage 5: Deterministic Recovery & Confidence Gate
1. **Deterministic Candidate Engine (`app.recovery.deterministic`)**:
   - Inspects candidate sources in strict hierarchical order:
     1. `ESTABLISHED` recovery memory (high repetition success).
     2. `VALIDATED` recovery memory (previously proven via execution).
     3. Configured provider transform rules (e.g. parameter aliasing `customerId` -> `customer_id`).
     4. Safe transient retry rules (e.g. respecting upstream `Retry-After` on 429).
2. **Confidence Gate (`app.recovery.deterministic.confidence_gate`)**:
   - Evaluates:
     - Evidence count from memory/rules.
     - Top candidate score.
     - Ambiguity margin (delta between top-1 and top-2 candidates).
   - If `score >= threshold (0.65)` and evidence exists:
     - **Sufficient**: Bypasses LLM entirely; proceeds straight to candidate pool (`LLM Avoidance`).
   - If `score < 0.65` or zero deterministic matches:
     - **Insufficient**: Triggers automated escalation to LLM fallback.

### Stage 6: LLM Fallback Reasoning (Optional Escalation)
1. **Provider Abstraction (`app.recovery.llm`)**:
   - Integrates with Gemini (Google GenAI SDK) and Groq (Groq SDK).
2. **Structured Candidate Generation**:
   - Sends sanitized schema and failure context in a zero-leak prompt template.
   - Enforces strict JSON Schema response: action type, parameter modification, and explanation.
   - **Crucial Rule**: LLM output is strictly treated as untrusted proposals; direct execution is prohibited.

### Stage 7: Candidate Ranking & Policy Engine
1. **Candidate Ranker (`app.recovery.ranking`)**:
   - Calculates unified composite score:
     $$\text{Score} = w_1 \cdot \text{Sim} + w_2 \cdot \text{HistRate} + w_3 \cdot \text{SchemaFit} + w_4 \cdot \text{Reliability}$$
   - LLM candidates receive a penalty adjustment ($0.85\times$) relative to verified memory.
2. **Three-Tier Policy Engine (`app.recovery.policy`)**:
   - `AUTO_ELIGIBLE`: Safe, reversible corrections (e.g., parameter rename, type cast, transient retry on idempotent `GET` / `PUT` / `POST` with idempotency key).
   - `APPROVAL_REQUIRED`: Potentially impactful changes (e.g., fallback endpoint alteration, payload structural mutations). Requires human operator confirmation via API/console.
   - `NEVER_AUTOMATIC`: Host changes, TLS verification disabling, non-idempotent blind retries. Hardcoded immutable rejection.

### Stage 8: Fail-Closed Safety Validator & Second Execution
1. **Safety Validator (`app.recovery.safety`)**:
   - Evaluates candidate before execution:
     - No credentials or auth headers introduced in mutations.
     - No host alteration (destination domain must match registered host).
     - Execution budget check: total upstream attempts $\le 2$.
2. **Corrected Execution (Attempt 2)**:
   - Applies the validated mutation to the request context.
   - Re-executes request against upstream API.
   - Note: If Attempt 2 fails, the recovery fails terminally; cascading loops are prevented.

### Stage 9: Outcome Recording & Memory Promotion
1. **Outcome Persistence (`app.memory`)**:
   - Records audit event, recovery case, latency, and tokens consumed.
2. **Knowledge Promotion Lifecycle**:
   - `PROPOSED`: New correction suggested by LLM.
   - `VALIDATED`: Execution succeeded on upstream API.
   - `ESTABLISHED`: Case has achieved repeated successful reuses without failure.
3. **Graph Update**:
   - Sinks edge `RECOVERY_CASE -[SUCCEEDED_WITH]-> CORRECTION` back to PostgreSQL/pgvector for instant deterministic retrieval in future requests.

---

## 3. State Machine & Lifecycle Matrix

| State | Trigger | Next State | Condition / Policy |
| :--- | :--- | :--- | :--- |
| `RECEIVED` | Client sends request | `PRE_EXEC_VALIDATED` | Input syntax valid |
| `UPSTREAM_ATTEMPT_1` | Dispatch to upstream | `SUCCESS` or `FAILED_ATTEMPT_1` | HTTP status check |
| `FAILED_ATTEMPT_1` | 4xx / 5xx / Timeout | `CLASSIFIED` | Normalized failure event generated |
| `CLASSIFIED` | Graph retrieval | `DETERMINISTIC_EVAL` | Context built without secrets |
| `DETERMINISTIC_EVAL` | Confidence check | `RANKING` or `LLM_ESCALATED` | High confidence vs. low confidence |
| `LLM_ESCALATED` | Provider call | `RANKING` | Structured candidates received |
| `RANKING` | Top candidate selected | `POLICY_CHECK` | Composite score calculated |
| `POLICY_CHECK` | Policy tier lookup | `SAFETY_EVAL` or `APPROVAL_WAIT` or `TERMINAL_REJECT` | AUTO vs. APPROVAL vs. NEVER |
| `SAFETY_EVAL` | Deterministic validator | `UPSTREAM_ATTEMPT_2` or `TERMINAL_REJECT` | Fail-closed security rules pass |
| `UPSTREAM_ATTEMPT_2`| Corrected dispatch | `RECOVERED` or `TERMINAL_FAILURE` | Final attempt limit enforced |
| `RECOVERED` | 2xx on Attempt 2 | `MEMORY_PROMOTED` | Promoted to VALIDATED / ESTABLISHED |

---

## 4. Database Schema Relationships

```mermaid
erDiagram
    APIS ||--o{ ENDPOINTS : has
    ENDPOINTS ||--o{ RECOVERY_CASES : targets
    RECOVERY_CASES ||--o{ CORRECTIONS : proposes
    RECOVERY_CASES ||--o{ RECOVERY_OUTCOMES : records
    GRAPH_NODES ||--o{ GRAPH_EDGES : connects_from
    GRAPH_NODES ||--o{ GRAPH_EDGES : connects_to
    EVALUATION_RUNS ||--o{ RECOVERY_CASES : benchmarks
```
