"""Synthetic negative controls. No frozen dataset dependencies."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.broker import resilience
from app.broker.contracts import Contract, ExecutionData
from app.broker.transforms import proposal
from app.registry.importers import measurement_projection, schema


def measure(value, unit="cm", state="cm", metric="span"):
    shape = schema(dict(type="object", required=[metric,"unit"], additionalProperties=False,
                        properties={metric:dict(type="integer",minimum=1,maximum=90),
                                    "unit":dict(type="string",enum=["cm"])}))
    meta = measurement_projection({"x-state":dict(metric=metric, unit=state)},{"application/json":shape})
    contract = Contract(dict(request=shape,transform_projection=1,**meta),version="2")
    return contract, ExecutionData({}, {}, {metric:value, "unit":unit})


@pytest.mark.parametrize("v", [[18],"18 cm"])
def test_measurement(v):
    contract, wire = measure(v)
    edits, fixed = proposal(contract,wire)
    assert fixed.body == {"span":18,"unit":"cm"} and wire.body["span"]==v
    assert "18" not in str(edits) and "cm" not in str(edits)
    assert contract.allows("contract_transform",edits,wire)
    assert not contract.allows("contract_transform",edits,measure("19 mm")[1])


@pytest.mark.parametrize("v", [[],[True],[3,4],[[1]],[91],"1.0 cm","9 kg","09 cm","3  cm","-0 cm","3 CM"])
def test_reject_lossy(v):
    assert proposal(*measure(v)) == ([],None)


def test_measurement_requires_context():
    for pair in (measure([3],state=None),measure("3 cm",unit="ft"),measure([3],metric="permission"),
                 measure([3],state="m"),measure("3 cm",metric="token")):
        assert proposal(*pair)==([],None)


def test_unique_query_alias():
    def alias(source, *keys):
        params = [dict(name=k,location="query",is_required=True,schema={"type":"string"}) for k in keys]
        contract = Contract(dict(parameters=params),version="1")
        return contract.query_alias(ExecutionData({}, {source:"raw"}, None))
    assert alias("postal-code","postal_code")==[dict(location="query",field="postal-code",rename_to="postal_code")]
    assert not alias("postal-code","postal_code","postalCode")
    assert not alias("user-role","user_role")
    assert not alias("postal-code","different")
    assert not alias("postal-code","postal_code","required")


@pytest.mark.parametrize("age,deadline,wait",[(57,30,True),(57,1,False),(1,65,False)])
async def test_wait_does_not_grant_quota(monkeypatch,age,deadline,wait):
    limit = resilience.get_settings().api_retries_per_minute
    oldest = datetime.now(timezone.utc)-timedelta(seconds=age)
    full = SimpleNamespace(one=lambda:(limit,oldest))
    free = SimpleNamespace(one=lambda:(limit-1,oldest))
    db = SimpleNamespace(info={},execute=AsyncMock(side_effect=[full,free]),scalar=AsyncMock(return_value=limit))
    sleep = AsyncMock()
    monkeypatch.setattr(resilience.asyncio,"sleep",sleep)
    monkeypatch.setattr(resilience,"history",AsyncMock(return_value=([],0)))
    monkeypatch.setattr(resilience,"remaining",lambda _:deadline)
    await resilience.smooth_boundary(db,{},"api")
    assert sleep.await_count==int(wait)
    # Another worker may have reserved the slot while we slept.
    with pytest.raises(HTTPException) as exc:
        await resilience.admission(db,{},"api","corr",retry=True)
    assert exc.value.status_code==429


def test_wire_recall_is_independent_of_execution():
    from collections import Counter
    from copy import deepcopy
    from app.evaluation.bench.build import exercise, replay
    from app.evaluation.bench.catalog import operations
    from app.evaluation.bench.oracle import author
    from app.evaluation.calibration.runner import score
    case = author(next(operations()),"parameter","query_spelling")
    exercise(case,Counter())
    obs = (*replay(case),0)
    trial = dict(arm="B0",calls=obs[0],candidate={"action":"parameter_rename","passed":True},
                 proposed_wire=case["allowed_corrections"][0],ranking=[],reused=None,result="failure")
    result = score(case,trial,obs)
    assert result["hit"] and not result["win"]
    trial["proposed_wire"] = deepcopy(case["original_request"])
    assert not score(case,trial,obs)["hit"]
    dispatched = (*replay(case,case["allowed_corrections"][0]),0)
    trial["calls"] = dispatched[0]
    with pytest.raises(ValueError,match="Dispatch drift"):
        score(case,trial,dispatched)
