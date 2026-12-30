"""Scoped pattern writes. All operations participate in the caller's transaction."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.failures.fingerprint import digest, identity, normalized_path
from app.models.application import Environment
from app.models.events import FailureEvent, FailurePattern, RequestEvent
from app.models.graph import GraphEdge, GraphNode
from app.models.registry import Api, ApiEndpoint

DEFAULT_APP = uuid.UUID(int=1)
DEFAULT_ENV = uuid.UUID(int=3)
DEFAULT_SCOPE = dict(application_id=DEFAULT_APP, environment_id=DEFAULT_ENV)


async def resolve_scope(db, api):
    scope = dict(application_id=api.application_id, environment_id=api.environment_id)
    env = await db.get(Environment, api.environment_id) if api.environment_id else None
    if not env or env.application_id != api.application_id:
        raise ValueError("API has no verified application/environment")
    return scope


def insert(db, model):
    return (sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert)(model)


def node(db, scope, kind, key, label, attributes):
    values = dict(**scope, node_type=kind, external_id=key)
    stmt = insert(db, GraphNode).values(**values, label=label[:256], attributes=attributes)
    created = db.scalar(stmt.on_conflict_do_nothing(
        index_elements=list(values)).returning(GraphNode.id))
    if created:
        return created
    return db.scalars(select(GraphNode.id).filter_by(**values)).one()


def check_endpoints(db, scope, source, target):
    ids = {source, target}
    found = db.scalars(select(GraphNode.id).where(
        GraphNode.application_id == scope["application_id"],
        GraphNode.environment_id == scope["environment_id"],
        GraphNode.id.in_(ids)))
    if set(found) != ids:
        raise ValueError("Graph endpoints must exist in the supplied application and environment")


def edge(db, scope, source, target, kind, *, observed=False, provenance=None):
    check_endpoints(db, scope, source, target)
    values = dict(**scope, source_node_id=source, target_node_id=target, edge_type=kind)
    stmt = insert(db, GraphEdge).values(**values, provenance=provenance or {"source": "broker"},
                                      verification_status="OBSERVED")
    if observed:
        stmt = stmt.on_conflict_do_update(index_elements=list(values), set_={
            "evidence_count": GraphEdge.evidence_count + 1})
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=list(values))
    db.execute(stmt)


def upsert_pattern(db, scope, *, fingerprint, api_id, endpoint_id, method, path,
                   failure_class, status, seen, historical=False):
    """Used for live observations and historical evidence. Never commit here."""
    attrs = {"method": method, "path": path, "historical": historical}
    pattern_node = node(db, scope, "FAILURE_PATTERN", fingerprint, failure_class, attrs)
    stmt = insert(db, FailurePattern).values(
        **scope, api_id=api_id, endpoint_id=endpoint_id, graph_node_id=pattern_node,
        fingerprint=fingerprint, failure_class=failure_class, http_status=status,
        first_seen_at=seen, last_seen_at=seen, attributes=attrs)
    sqlite = db.get_bind().dialect.name == "sqlite"
    stmt = stmt.on_conflict_do_update(
        index_elements=["application_id", "environment_id", "fingerprint"],
        set_={"occurrence_count": FailurePattern.occurrence_count + 1,
              "first_seen_at": (func.min if sqlite else func.least)(FailurePattern.first_seen_at, seen),
              "last_seen_at": (func.max if sqlite else func.greatest)(FailurePattern.last_seen_at, seen)},
    ).returning(FailurePattern)
    pattern = db.scalars(stmt, execution_options={"populate_existing": True}).one()
    if pattern.graph_node_id != pattern_node or pattern.api_id != api_id:
        raise ValueError("Inconsistent pattern identity")
    if pattern.occurrence_count == 1:
        app = node(db, scope, "APPLICATION", str(scope["application_id"]), "Application", {})
        api = node(db, scope, "API", str(api_id), f"API {api_id}", {})
        endpoint = node(db, scope, "ENDPOINT", digest([str(api_id), method, path]),
                        f"{method} {path}", {"method": method, "path": path})
        edge(db, scope, app, api, "CONTAINS_API")
        edge(db, scope, api, endpoint, "HAS_ENDPOINT")
        edge(db, scope, endpoint, pattern_node, "AFFECTS")
    else:
        updated = db.execute(update(GraphEdge).filter_by(
            **scope, target_node_id=pattern_node, edge_type="AFFECTS"
        ).values(evidence_count=pattern.occurrence_count))
        if updated.rowcount != 1:
            raise ValueError("Missing or ambiguous pattern edge")
    return pattern


def link_case(db, pattern, case):
    scope = dict(application_id=pattern.application_id, environment_id=pattern.environment_id)
    if case.api_id != pattern.api_id or any(getattr(case, k) != v for k, v in scope.items()):
        raise ValueError("Recovery case outside pattern scope")
    case.failure_pattern_id = pattern.id
    if not case.graph_node_id:
        case.graph_node_id = node(db, scope, "RECOVERY_CASE", str(case.id), "Recovery case", {})
    edge(db, scope, pattern.graph_node_id, case.graph_node_id, "RESOLVED_BY", observed=True)


def record(db, request, scope, failure=None, *, number=1, status=None, latency=None, broker_mode=None, verification=None):
    """Claim an execution before incrementing counters. Repeat delivery is a no-op."""
    api = db.get(Api, request.api_id)
    if not api or any(getattr(api, key) != value for key, value in scope.items()):
        raise ValueError("Request outside API scope")
    path = normalized_path(request.endpoint_path)
    context = {}
    if failure:
        fp, path, keys, schema = identity(request, failure, scope)
        status = failure.http_status
        context = {"fingerprint": fp, "schema_signature": schema}
    if verification:
        context["verification"] = verification
    if broker_mode is not None:
        context["broker_mode"] = broker_mode if broker_mode in ("auto", "manual", "disabled") else "other"
    endpoint_id = db.scalar(select(ApiEndpoint.id).filter_by(
        api_id=request.api_id, method=request.method, is_active=True
    ).where((ApiEndpoint.path == path) | (ApiEndpoint.match_path == path))
      .order_by((ApiEndpoint.path == path).desc(), ApiEndpoint.id).limit(1))
    event_id = uuid.uuid5(request.correlation_id, f"{request.api_id}:{number}")
    claim = insert(db, RequestEvent).values(
        **scope, id=event_id, correlation_id=request.correlation_id, api_id=request.api_id,
        endpoint_id=endpoint_id, method=request.method, url=path, attempt_number=number,
        http_status=status, upstream_latency_ms=latency, is_success=None if verification == "pending" else failure is None,
        actor_id=db.info.get("actor_id"), request_context=context).on_conflict_do_nothing(index_elements=["id"])
    if not db.scalar(claim.returning(RequestEvent.id)):
        previous = db.get(RequestEvent, event_id)
        if (previous.request_context != context or previous.url != path
                or previous.method != request.method or previous.http_status != status
                or any(getattr(previous, k) != v for k, v in scope.items())):
            raise ValueError("Conflicting execution identity")
        return previous.failure_event if failure else previous
    if not failure:
        return db.get(RequestEvent, event_id)
    from app.failures.lifecycle import route
    fp, parent = route(db, scope, request, fp)
    pattern = upsert_pattern(
        db, scope, fingerprint=fp, api_id=request.api_id, endpoint_id=endpoint_id,
        method=request.method, path=path, failure_class=failure.failure_class,
        status=status, seen=datetime.now(timezone.utc))
    if parent is not None and pattern.occurrence_count == 1:
        edge(db, scope, pattern.graph_node_id, parent.graph_node_id, "SPLIT_FROM",
             provenance={"source": "operator", "audit_id": parent.attributes["split_audit_id"]})
    event = FailureEvent(
        **scope, request_event_id=event_id, correlation_id=request.correlation_id,
        failure_pattern=pattern, failure_class=failure.failure_class,
        failure_signature=failure.failure_signature, http_status=status,
        error_detail={"error_keys": keys}, classifier_confidence=failure.classifier_confidence,
        is_recoverable=failure.is_recoverable)
    db.add(event)
    db.flush()
    return event
