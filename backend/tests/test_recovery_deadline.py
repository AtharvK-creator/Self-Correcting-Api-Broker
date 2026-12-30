"""Boundary checks without depending on scheduler speed or changing the loop clock."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.broker import resilience


@pytest.fixture
def clock(monkeypatch):
    counter = SimpleNamespace(now=100.0)
    monkeypatch.setattr(resilience, "time", SimpleNamespace(monotonic=lambda: counter.now))
    return counter


@pytest.mark.parametrize("arrival,accepted", [(104.999,True), (105,False), (105.001,False)])
async def test_recovery_window_includes_initial_io_and_processing(clock, arrival, accepted):
    db = SimpleNamespace(info={"deadline":165})
    await resilience.call(db, AsyncMock(return_value="error"), original=True)
    clock.now = 102
    resilience.bound_recovery(db)
    assert resilience.remaining(db) == 3

    async def response():
        clock.now = arrival
        return "committed"

    if accepted:
        assert await resilience.call(db, response) == "committed"
    else:
        with pytest.raises(resilience.DeadlineExceeded) as err:
            await resilience.call(db, response)
        assert err.value.dispatched


async def test_shorter_request_deadline_and_no_call_when_expired(clock):
    db = SimpleNamespace(info={"deadline":101})
    resilience.bound_recovery(db)
    clock.now = 101
    transport = AsyncMock()
    with pytest.raises(resilience.DeadlineExceeded) as err:
        await resilience.call(db, transport)
    assert not err.value.dispatched
    transport.assert_not_awaited()


async def test_timeout_even_when_transport_swallows_cancellation():
    db = SimpleNamespace(info={})

    async def ignores_cancel():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return "committed"

    db.info["deadline"] = resilience.time.monotonic() + .05
    with pytest.raises(resilience.DeadlineExceeded) as err:
        await resilience.call(db, ignores_cancel)
    assert err.value.dispatched


async def test_caller_interruption_propagates(clock):
    with pytest.raises(asyncio.CancelledError):
        await resilience.call(SimpleNamespace(info={"deadline":110}),
                              AsyncMock(side_effect=asyncio.CancelledError))


async def test_retry_after_must_fit_remaining_window(clock, monkeypatch):
    db = SimpleNamespace(info={"deadline":165, "original_dispatch":99})
    resilience.bound_recovery(db)
    sleep = AsyncMock()
    monkeypatch.setattr(resilience, "history", AsyncMock(return_value=([],1)))
    monkeypatch.setattr(resilience.asyncio, "sleep", sleep)
    assert not await resilience.backoff(db, {}, "api", 4)
    sleep.assert_not_awaited()
