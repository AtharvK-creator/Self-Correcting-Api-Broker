"""Pattern lifecycle decisions are scoped, transactional and operator initiated."""
import re
import uuid

from sqlalchemy import select, text

from app.failures.fingerprint import digest, safe_field
from app.failures.patterns import edge
from app.models.events import FailurePattern
from app.models.graph import GraphEdge
from app.models.recovery import AuditEvent


class Conflict(ValueError):
    pass


def lock_api(db, api_id, *, exclusive=False):
    # Concurrent ingestion shares the lock. Admin operations serialize against
    # ingestion and one another until their graph, stats and audit writes commit.
    if db.get_bind().dialect.name == "postgresql":
        key = int(digest(["pattern-lifecycle", str(api_id)])[:15], 16)
        statement = ("SELECT pg_advisory_xact_lock(:key)" if exclusive
                     else "SELECT pg_advisory_xact_lock_shared(:key)")
        db.execute(text(statement), {"key": key})


def _locked(db, scope, source_id, target_id=None):
    ids = {source_id} if target_id is None else {source_id, target_id}
    query = select(FailurePattern).filter_by(**scope)
    source = db.scalar(query.filter_by(id=source_id))
    if not source:
        raise LookupError("Pattern outside scope")
    if not source.api_id:
        raise Conflict("Pattern has no verified API")
    lock_api(db, source.api_id, exclusive=True)
    rows = db.scalars(query.where(FailurePattern.id.in_(ids)).order_by(FailurePattern.id)
                      .with_for_update().execution_options(populate_existing=True))
    patterns = {p.id: p for p in rows}
    if patterns.keys() != ids:
        raise LookupError("Pattern outside scope")
    return patterns


def _audit(db, scope, actor_id, operation, detail):
    event = AuditEvent(**scope, actor_id=actor_id, event_type=operation,
                       correlation_id=uuid.uuid4(), detail=detail)
    db.add(event)
    db.flush()
    return event.id


def _endpoint(pattern):
    return (pattern.api_id, pattern.endpoint_id, pattern.attributes.get("method"),
            pattern.attributes.get("path"), pattern.failure_class, pattern.http_status)


def merge(db, scope, actor_id, source_id, target_id):
    if source_id == target_id:
        raise Conflict("Cannot merge a pattern into itself")
    patterns = _locked(db, scope, source_id, target_id)
    source, target = patterns[source_id], patterns[target_id]
    if source.status != "ACTIVE" or target.status != "ACTIVE":
        raise Conflict("Both patterns must be active")
    if _endpoint(source) != _endpoint(target) or not all(_endpoint(source)[2:4]):
        raise Conflict("Only matching endpoints, classes and statuses can merge")
    if source.attributes.get("split_fingerprint") or target.attributes.get("split_fingerprint"):
        raise Conflict("An active split rule must retain its own identity")
    if source.attributes.get("historical") != target.attributes.get("historical"):
        raise Conflict("Historical and live fingerprints are separate namespaces")

    previous = target.occurrence_count
    source.status = "MERGED"
    target.occurrence_count += source.occurrence_count
    target.first_seen_at = min(source.first_seen_at, target.first_seen_at)
    target.last_seen_at = max(source.last_seen_at, target.last_seen_at)
    affects = db.scalars(select(GraphEdge).filter_by(
        **scope, target_node_id=target.graph_node_id, edge_type="AFFECTS")).one()
    affects.evidence_count = target.occurrence_count
    audit_id = _audit(db, scope, actor_id, "PATTERN_MERGED", {
        "source_id": str(source_id), "target_id": str(target_id),
        "source_count": source.occurrence_count, "previous_target_count": previous,
        "combined_count": target.occurrence_count,
    })
    edge(db, scope, source.graph_node_id, target.graph_node_id, "MERGED_INTO",
         provenance={"source": "operator", "audit_id": str(audit_id)})
    return {"audit_id": audit_id, "source_id": source_id, "target_id": target_id,
            "occurrence_count": target.occurrence_count}


def split(db, scope, actor_id, source_id, header):
    """Refine one v1 fingerprint on header presence. Never read its value."""
    header = header.lower()
    if not (safe_field(header) and re.fullmatch(r"x-[a-z0-9-]{1,48}", header)
            and not re.search(r"key|bearer|jwt|csrf|xsrf|passwd|session|private", header)):
        raise Conflict("Specify a non-sensitive X- header name")
    source = _locked(db, scope, source_id)[source_id]
    if source.status != "ACTIVE" or not source.fingerprint.startswith("fp_v1_"):
        raise Conflict("A split requires an active v1 pattern")
    if source.attributes.get("split_fingerprint"):
        raise Conflict("This pattern already has a split rule")
    refined = "fp_v2_" + digest([source.fingerprint, "header_present", header])
    audit_id = _audit(db, scope, actor_id, "PATTERN_SPLIT", {
        "source_id": str(source.id), "header_present": header,
        "new_fingerprint": refined, "retained_events": source.occurrence_count,
    })
    source.attributes = {**source.attributes, "split_header": header,
                         "split_fingerprint": refined, "split_audit_id": str(audit_id)}
    db.flush()
    return {"audit_id": audit_id, "source_id": source_id, "new_fingerprint": refined}


def route(db, scope, request, fingerprint):
    """Resolve the current destination without moving earlier events or cases."""
    lock_api(db, request.api_id)
    query = select(FailurePattern).filter_by(**scope, api_id=request.api_id).execution_options(
        populate_existing=True)
    pattern = db.scalar(query.filter_by(fingerprint=fingerprint))
    parent = None
    visited = set()
    while pattern:
        if pattern.id in visited:
            raise Conflict("Pattern lineage cycle")
        visited.add(pattern.id)
        if pattern.status == "MERGED":
            destination = db.scalars(select(GraphEdge.target_node_id).filter_by(
                **scope, source_node_id=pattern.graph_node_id, edge_type="MERGED_INTO")).one()
            pattern = db.scalars(query.filter_by(graph_node_id=destination)).one()
            fingerprint = pattern.fingerprint
            continue
        if pattern.status != "ACTIVE":
            raise Conflict("Inactive pattern")
        header = pattern.attributes.get("split_header")
        if header and header in {name.lower() for name in request.headers}:
            fingerprint = pattern.attributes["split_fingerprint"]
            parent = pattern
            pattern = db.scalar(query.filter_by(fingerprint=fingerprint))
            continue
        break
    return fingerprint, parent if pattern is None else None
