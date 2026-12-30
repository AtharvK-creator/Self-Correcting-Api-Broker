from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from app.config import get_settings
from app.evaluation.runner import measure_provider
from app.recovery.llm.base import LLMInvocationResult


@pytest.mark.asyncio
@pytest.mark.parametrize("budget, bound, count, env", [
    (None, .01, 1, "testing"), ("0.049", .01, 1, "testing"), ("NaN", .01, 1, "testing"),
    ("Infinity", .01, 1, "testing"), ("1", None, 1, "testing"), ("1", .1, 1, "testing"),
    ("1", .01, 0, "testing"), ("1", .01, 11, "testing"), ("1", .01, 1, "production"),
])
async def test_unapproved_run_never_constructs_provider(monkeypatch, budget, bound, count, env):
    factory = Mock()
    monkeypatch.setattr("app.recovery.llm.providers.get_llm_provider", factory)
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", env)
    monkeypatch.setattr(settings, "llm_call_upper_bound_usd", bound)
    monkeypatch.setattr(settings, "gemini_api_key", "synthetic-key")
    with pytest.raises(ValueError):
        await measure_provider("gemini", count, Decimal(budget) if budget else None)
    factory.assert_not_called()


@pytest.mark.asyncio
async def test_failed_trials_consume_budget_and_hide_provider_response(monkeypatch):
    fake = Mock()
    fake.get_model_version.return_value = "fixture"
    fake.generate_candidates = AsyncMock(return_value=LLMInvocationResult([], 0, 0, 5, False, error="PRIVATE"))
    monkeypatch.setattr("app.recovery.llm.providers.get_llm_provider", lambda name: fake)
    monkeypatch.setattr("app.evaluation.runner.asyncio.sleep", AsyncMock())
    monkeypatch.setattr(get_settings(), "llm_call_upper_bound_usd", .01)
    monkeypatch.setattr(get_settings(), "gemini_api_key", "synthetic-key")
    report = await measure_provider("gemini", 1, Decimal("0.05"))
    assert report["summary"]["reserved_usd"] == "0.05"
    assert fake.generate_candidates.await_count == report["summary"]["provider_errors"] == 5
    assert report["summary"]["upstream_calls"] == 0
    assert "PRIVATE" not in str(report) and "synthetic-key" not in str(report)
