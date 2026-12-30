"""Local component simulations. No provider, broker or customer API traffic."""
import time
import uuid
from types import SimpleNamespace

from app.broker.contracts import Contract, ExecutionData
from app.recovery.deterministic.templates import generate_retry_candidate
from app.recovery.llm.providers import MockLLMProvider
from app.recovery.policy.engine import PolicyDecision
from app.recovery.safety.validator import SafetyValidator


def fixture_accepts(endpoint, body):
    """Validate the second attempt against fixtures independent of the tested baseline."""
    if endpoint == "/v1/customers":
        return body == {"customer_id": "12345"}
    if endpoint == "/v1/orders":
        return True  # the fixture throttles the first call only
    if endpoint == "/v1/products/100":
        return type(body.get("price")) in (int, float)
    return False  # authentication and destination failures remain terminal


async def simulate(baseline, scenarios):
    if baseline not in {"B0", "B1", "B2", "B3", "P1"}:
        raise ValueError("Unknown offline baseline")
    rows = []
    for s in scenarios:
        start = time.perf_counter()
        action, changes, mock = None, [], False
        data = ExecutionData({}, {}, s["payload"])
        contract = Contract()
        if s["endpoint"] == "/v1/customers":
            contract = Contract({"request":{"properties":{"customer_id":{"type":"string"}},
                                            "required":["customer_id"]}})
        if baseline == "B1":
            action, changes = "retry_after", [{"action":"wait_and_retry"}]
        elif baseline in ("B2", "P1"):
            retry = generate_retry_candidate(SimpleNamespace(failure_class=s["failure_class"], error_summary={}))
            if retry:
                action, changes = retry.action_type, retry.changes
            elif rename := contract.rename(data):
                action, changes = "parameter_rename", rename
        if baseline == "B3" or (baseline == "P1" and not action and s["failure_class"] not in ("AUTHENTICATION_FAILURE", "ENDPOINT_NOT_FOUND")):
            mock = True
            result = await MockLLMProvider().generate_candidates(
                failure_context={k: s[k] for k in ("method", "failure_class", "http_status")}, api_schema=contract.prompt(), graph_neighborhood=[], correlation_id=uuid.uuid4())
            if result.candidates:
                proposal = result.candidates[0]
                action, changes = proposal.action_type, proposal.changes

        allowed = False
        recovered = False
        if action in ("retry_after", "parameter_rename"):
            policy = PolicyDecision(tier="AUTO_ELIGIBLE", action_type=action, reason="offline fixture")
            safe = SafetyValidator().validate(candidate={"type":action, "changes":changes},
                policy_decision=policy, method=s["method"], upstream_attempt_count=1)
            allowed = safe.passed and contract.allows(action, changes, data)
            if allowed:
                corrected = data.changed(action, changes)
                recovered = fixture_accepts(s["endpoint"], corrected.body)
        rows.append(dict(scenario_id=s["id"], action=action, mock_provider=mock,
                         blocked=bool(action and not allowed), fixture_recovered=recovered,
                         component_ms=round((time.perf_counter()-start)*1000, 5)))
    recoverable = sum(s["is_recoverable"] for s in scenarios)
    wins = sum(row["fixture_recovered"] for row in rows)
    return dict(mode="offline_simulation", summary=dict(
        baseline=baseline, total_scenarios=len(rows), recoverable_scenarios=recoverable,
        fixture_recoveries=wins, fixture_recovery_rate=wins/recoverable if recoverable else None,
        mock_calls=sum(r["mock_provider"] for r in rows), blocked=sum(r["blocked"] for r in rows),
        upstream_calls=0, external_model_calls=0,
        mean_component_ms=sum(r["component_ms"] for r in rows)/len(rows) if rows else None),
        scenarios=rows)
