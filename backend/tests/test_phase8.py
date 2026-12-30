import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.broker.contracts import Contract, ExecutionData
from app.broker.normalization import normalize_request
from app.broker.upstream import SSRFError, execute_upstream
from app.config import get_settings
from app.evaluation.offline import simulate
from app.evaluation.runner import EvaluationRunner, TEST_SCENARIOS
from app.models.recovery import CorrectionCandidate, PROVENANCE_LLM
from app.recovery.llm.base import LLMInvocationResult
from app.recovery.ranking.ranker import rank_candidates


def test_query_rename_does_not_mutate_body_or_overwrite():
    data = ExecutionData({}, {"customerId": 7}, {"customerId": 9})
    contract = Contract({"parameters": [dict(name="customer_id", location="query", is_required=True,
                                            schema={"type": "integer"})]})
    changes = contract.rename(data)
    corrected = data.changed("parameter_rename", changes)
    assert corrected.query_params == {"customer_id": 7}
    assert data.query_params == {"customerId": 7} and corrected.body == {"customerId": 9}
    assert not contract.allows("parameter_rename", changes, corrected)
    assert not contract.allows("parameter_rename", changes * 2, data)


def test_schema_and_business_outcomes():
    contract = Contract({"responses": {"200": {"application/json": {"$ref": "#/components/schemas/Reply"}}}},
                        {"Reply": {"type": "array", "items": {"type": "integer"}}})
    def outcome(body, status=200):
        return contract.outcome(SimpleNamespace(body=body, status_code=status, is_success=True))
    assert outcome([1]) == "verified"
    assert outcome([True]) == "response_schema_mismatch"
    assert outcome([], 201) == "unexpected_status"
    assert outcome([], 302) == "http_failure"
    for body in ({"error": "rejected"}, {"ok": False}, {"status": "FAILED"}, {"errors": ["invalid"]}):
        assert outcome(body) == "business_failure"


def test_rank_uses_individual_evidence_and_orm_provenance():
    model = CorrectionCandidate(action_type="parameter_rename", provenance=PROVENANCE_LLM, confidence=1)
    local = dict(type="parameter_rename", confidence=0.7, source_detail={"signals": {"historical_success": 1}})
    best, second = rank_candidates([model, local], provenance_quality=1)
    assert best.candidate is local and second.source_reliability == 0.85
    assert best.rank_score > second.rank_score


async def test_wire_and_redaction(monkeypatch):
    corr = uuid.uuid4()
    args = dict(headers={"Authorization": "Bearer CANARY", "Idempotency-Key": "CANARY"},
                body={"items": [{"accessToken": "CANARY"}]}, query_params={"api_key": "CANARY"},
                correlation_id=corr, method="PUT")
    safe = normalize_request(api_id=uuid.uuid4(), endpoint_path="/orders", **args)
    assert "CANARY" not in safe.model_dump_json()
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr("socket.getaddrinfo", lambda *args: [(None, None, None, None, ("93.184.216.34", 0))])
    async def send(self, request, **kwargs):
        assert request.headers["authorization"] == "Bearer CANARY"
        assert request.url.params["api_key"] == "CANARY" and b"CANARY" in request.content
        return httpx.Response(200, json={"ok": True}, request=request)
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    response = await execute_upstream(url="https://orders.example.org/orders", registered_host="orders.example.org", **args)
    assert response.is_success
    with pytest.raises(SSRFError):
        await execute_upstream(url="http://orders.example.org/orders", registered_host="orders.example.org", **args)


@pytest.mark.parametrize("baseline", ["B0", "B1", "B2", "B3", "P1"])
async def test_offline_metrics(baseline):
    result = await simulate(baseline, TEST_SCENARIOS)
    metrics = result["summary"]
    assert result["mode"] == "offline_simulation"
    assert metrics["upstream_calls"] == metrics["external_model_calls"] == 0
    assert metrics["fixture_recoveries"] == sum(row["fixture_recovered"] for row in result["scenarios"])
    assert bool(metrics["mock_calls"]) == (baseline in ("B3", "P1"))
    assert not any(row["fixture_recovered"] for row in result["scenarios"][2:])
    assert "recovery_rate" not in metrics and "avg_latency_ms" not in metrics


async def test_provider_trial_accounting(monkeypatch):
    fake = SimpleNamespace(get_model_version=lambda: "stub", generate_candidates=AsyncMock(
        return_value=LLMInvocationResult([], 1, 2, 3, True)))
    monkeypatch.setattr("app.recovery.llm.providers.get_llm_provider", lambda name: fake)
    monkeypatch.setattr("app.evaluation.runner.asyncio.sleep", AsyncMock())
    monkeypatch.setattr(get_settings(), "llm_enabled", True)
    db = AsyncMock()
    db.scalar.return_value = SimpleNamespace(baseline="B3-GROQ-5TRIAL")
    from decimal import Decimal
    monkeypatch.setattr(get_settings(), "llm_call_upper_bound_usd", 0.001)
    monkeypatch.setattr(get_settings(), "groq_api_key", "stub")
    run = await EvaluationRunner(db).execute_run(uuid.uuid4(), budget_usd=Decimal("0.025"))
    summary = run.results["summary"]
    assert run.results["mode"] == "provider_proposals_only"
    assert summary["total_trials"] == fake.generate_candidates.await_count == 25
    assert summary["total_tokens"] == 75 and summary["upstream_calls"] == 0
    assert "recovery_rate" not in summary
