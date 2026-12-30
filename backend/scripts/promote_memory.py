"""Operator-only, two-step environment promotion. Run with the maintenance database role."""
import argparse
import asyncio
import uuid
from types import SimpleNamespace

from sqlalchemy import select

from app.api.v1.approvals import _fresh, _proposal
from app.broker.contracts import contract_for
from app.database import _get_session_factory
from app.failures.fingerprint import digest
from app.failures.patterns import link_case
from app.models.application import Environment
from app.models.events import FailurePattern
from app.models.recovery import ApprovalRequest, AuditEvent, CorrectionCandidate, RecoveryCase
from app.models.registry import Api, ApiEndpoint
from app.models.users import User, UserScope
from app.recovery.orchestrator import _supported_changes
from app.recovery.policy.engine import PolicyEngine


def require(value):
    if not value:
        raise ValueError("Promotion eligibility check failed")
    return value


async def authorized(db, actor, env, roles):
    user = require(await db.get(User, actor))
    require(user.is_active and user.role in roles)
    require((user.default_application_id, user.default_environment_id) == (env.application_id, env.id)
            or await db.get(UserScope, (user.id, env.application_id, env.id)))


async def endpoint(db, pattern):
    scope = dict(application_id=pattern.application_id, environment_id=pattern.environment_id)
    require(pattern.status == "ACTIVE" and pattern.fingerprint.startswith("fp_v1_")
            and not pattern.attributes.get("historical"))
    require(await db.scalar(select(Api).filter_by(**scope, id=pattern.api_id, is_active=True)))
    ep = require(await db.scalar(select(ApiEndpoint).filter_by(
        id=pattern.endpoint_id, api_id=pattern.api_id, is_active=True)))
    contract = await contract_for(db, scope, SimpleNamespace(
        api_id=ep.api_id, method=ep.method, endpoint_path=ep.path))
    require(contract.version and contract.snapshot.get("import_id"))
    schema = {k: v for k, v in contract.snapshot.items() if k != "import_id"}
    require("$ref" not in str(schema) or contract.definitions)
    return contract.version, digest([ep.method, ep.path, ep.is_idempotent, schema, contract.definitions])


async def promote(db, actor, case_id, pattern_id, approval_id=None):
    source = require(await db.get(RecoveryCase, case_id, with_for_update=True))
    target = require(await db.get(FailurePattern, pattern_id, with_for_update=True))
    origin = require(await db.get(FailurePattern, source.failure_pattern_id))
    require(source.maturity == "ESTABLISHED" and source.success_count >= 5
            and origin.api_id == source.api_id and origin.environment_id == source.environment_id
            and origin.application_id == source.application_id == target.application_id
            and origin.failure_class == target.failure_class and origin.http_status == target.http_status)
    before = require(await db.get(Environment, source.environment_id))
    after = require(await db.get(Environment, target.environment_id))
    require(before.name in ("development", "staging") and after.name == "production")
    for env in (before, after):
        await authorized(db, actor, env, {"ADMIN"})
    version, schema = await endpoint(db, origin)
    target_version, target_schema = await endpoint(db, target)
    require(schema == target_schema and str(source.version_id) == version)
    scope = dict(application_id=after.application_id, environment_id=after.id)
    action, changes = source.correction["type"], source.correction["changes"]
    fields = {edit.get("field"): None for edit in changes}
    require(_supported_changes(action, changes, SimpleNamespace(body=fields, query_params=fields)))
    require((await PolicyEngine(db, scope).classify_action(action)).is_auto_eligible)
    details = dict(requester=str(actor), source_case=str(case_id), target_pattern=str(pattern_id),
                   version=target_version, schema=schema, method=target.attributes["method"],
                   path=target.attributes["path"], api_id=str(target.api_id))
    if not approval_id:
        candidate = CorrectionCandidate(**scope, correlation_id=uuid.uuid4(), action_type=action,
            changes=changes, provenance="PROMOTION", policy_tier="APPROVAL_REQUIRED", source_detail=details)
        db.add(candidate)
        await db.flush()
        approval = ApprovalRequest(**scope, candidate_id=candidate.id, correlation_id=candidate.correlation_id,
                                   justification="Review promotion of a verified correction to production")
        db.add(approval)
        await db.flush()
        event = "PROMOTION_REQUESTED"
    else:
        approval = require(await db.scalar(select(ApprovalRequest).filter_by(
            **scope, id=approval_id, status="APPROVED").with_for_update()))
        _fresh(approval)
        require(approval.reviewer_id and approval.reviewer_id != actor)
        await authorized(db, approval.reviewer_id, after, {"ADMIN", "REVIEWER"})
        candidate = require(await db.scalar(select(CorrectionCandidate).filter_by(
            **scope, id=approval.candidate_id, provenance="PROMOTION", correlation_id=approval.correlation_id)))
        audit = require(await db.scalar(select(AuditEvent).filter_by(**scope, candidate_id=candidate.id,
            event_type="APPROVAL_APPROVED", actor_id=approval.reviewer_id, correlation_id=approval.correlation_id)))
        require(candidate.source_detail == details and candidate.action_type == action and candidate.changes == changes
                and audit.detail.get("binding") == _proposal(candidate) and audit.detail["approval_id"] == str(approval.id))
        existing = await db.scalars(select(RecoveryCase).filter_by(**scope, failure_pattern_id=target.id,
                                                                  version_id=uuid.UUID(target_version)))
        require(all(row.correction != source.correction for row in existing))
        # Production earns its own outcomes. No staging counts or confidence are transferred.
        case = RecoveryCase(**scope, failure_pattern_id=target.id, api_id=target.api_id, endpoint_id=target.endpoint_id,
            version_id=uuid.UUID(target_version), context_signature=target.fingerprint, failure_signature=target.fingerprint,
            source="PROMOTION", correction=source.correction, maturity="VALIDATED", confidence=0.5)
        db.add(case)
        await db.flush()
        await db.run_sync(link_case, target, case)
        candidate.recovery_case_id = case.id
        approval.status = "PROMOTED"
        event = "MEMORY_PROMOTED"
    for env in (before, after):
        db.add(AuditEvent(application_id=env.application_id, environment_id=env.id, actor_id=actor,
                          event_type=event, correlation_id=approval.correlation_id, detail={"approval_id": str(approval.id)},
                          recovery_case_id=case_id if env == before else candidate.recovery_case_id))
    return approval.id


async def main():
    parser = argparse.ArgumentParser()
    for name in ("actor", "case", "pattern", "approval"):
        parser.add_argument("--"+name, type=uuid.UUID, required=name != "approval")
    args = parser.parse_args()
    async with _get_session_factory().begin() as db:
        result = await promote(db, args.actor, args.case, args.pattern, args.approval)
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
