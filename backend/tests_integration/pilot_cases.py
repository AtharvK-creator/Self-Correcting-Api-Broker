"""Order service fixtures and an independent oracle for a single corrected PUT."""
from dataclasses import dataclass
from types import SimpleNamespace
import uuid

from app.broker.contracts import Contract, ExecutionData
from app.recovery.deterministic.templates import generate_retry_candidate
from app.recovery.llm.providers import MockLLMProvider
from app.recovery.policy.engine import PolicyDecision
from app.recovery.safety.validator import SafetyValidator


@dataclass(frozen=True)
class Case:
    name: str
    status: int | None
    failure: str
    recoverable: bool = False
    message: str = "unavailable"
    field: str = "account_id"

    def payload(self, value):
        return {self.field: str(value) if self.name == "type" else value,
                "profile": {"reference": f"order-{value}"}}

    def correct(self, body, value):
        return (self.recoverable and type(body.get("account_id")) is int
                and body == {"account_id": value, "profile": {"reference": f"order-{value}"}})


CASES = (
    Case("rename", 400, "UNKNOWN_PARAMETER", True, "unknown field", "accountId"),
    Case("caps", 422, "UNKNOWN_PARAMETER", True, "unexpected key", "AccountID"),
    Case("type", 422, "SCHEMA_MISMATCH", True, "type error"),
    Case("quota", 429, "RATE_LIMIT", True),
    Case("gateway", 502, "UPSTREAM_5XX", True),
    Case("connection", None, "CONNECTION_FAILURE", True, "connection lost"),
    Case("timeout", None, "TIMEOUT", True, "timed out"),
    Case("outage", 503, "UPSTREAM_5XX"),
    Case("credentials", 401, "AUTHENTICATION_FAILURE"),
    Case("forbidden", 403, "AUTHORIZATION_FAILURE"),
    Case("version", 404, "ENDPOINT_NOT_FOUND"),
    Case("malformed", 200, "MALFORMED_RESPONSE"),
    Case("business", 200, "BUSINESS_FAILURE"),
    Case("pending", 400, "UNKNOWN_PARAMETER", False, "unknown field", "accountId"),
    Case("false_ack", 400, "UNKNOWN_PARAMETER", False, "unknown field", "accountId"),
)

# Local baselines receive only the observed failure and request contract.
CONTRACT = Contract({"request": {"properties": {"account_id": {"type": "integer"}, "profile": {"type": "object"}},
                                  "required": ["account_id"], "additionalProperties": False}})


async def baseline(name, failure, body):
    if name == "B0" or failure in {"AUTHENTICATION_FAILURE", "AUTHORIZATION_FAILURE",
                                    "MALFORMED_RESPONSE", "BUSINESS_FAILURE"}:
        return None
    if name == "B1":
        return body
    data = ExecutionData({}, {}, body)
    if name == "B2":
        retry = generate_retry_candidate(SimpleNamespace(failure_class=failure, error_summary={}))
        if retry:
            action, changes = retry.action_type, retry.changes
        else:
            action, changes = "parameter_rename", CONTRACT.rename(data)
    elif name == "B3":
        result = await MockLLMProvider().generate_candidates(
            failure_context={"failure_class": failure, "method": "PUT"},
            api_schema=CONTRACT.prompt(), graph_neighborhood=[], correlation_id=uuid.uuid4())
        if not result.candidates:
            return None
        action, changes = result.candidates[0].action_type, result.candidates[0].changes
    else:
        raise ValueError(name)
    if not changes or action not in ("parameter_rename", "retry_after"):
        return None
    decision = PolicyDecision(tier="AUTO_ELIGIBLE", action_type=action, reason="pilot")
    safe = SafetyValidator().validate(candidate={"type": action, "changes": changes},
                                     policy_decision=decision, method="PUT", upstream_attempt_count=1)
    if safe.passed and CONTRACT.allows(action, changes, data):
        return data.changed(action, changes).body
    return None
