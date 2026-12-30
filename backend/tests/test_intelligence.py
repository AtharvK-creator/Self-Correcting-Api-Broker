import pytest

from app.config import get_settings
from app.registry.importers import schema, measurement_projection
from app.broker.contracts import Contract, ExecutionData
from app.broker.declared import projection
from app.broker.transforms import proposal, supported
from app.evaluation.calibration.provider import fixture
from app.evaluation.calibration.transfer import probes, Evidence, Endpoint


def closed(**fields):
    return dict(type="object",properties=fields,required=list(fields),additionalProperties=False)


def attempt(shape,rule,body):
    op = {"x-scap-repair":rule,"x-state":{"metric":"depth","unit":"mm"}}
    request = {"application/json":schema(shape)}
    snapshot = dict(request=request,responses={},transform_projection=1,
                    **projection(op),**measurement_projection(op,request))
    contract = Contract(snapshot,version="3")
    data = ExecutionData({}, {}, body)
    edits,wire = proposal(contract,data)
    if edits:
        assert supported(edits) and contract.allows("contract_transform",edits,data)
        assert body!=wire.body and contract.request_valid(wire)
        return wire.body


number = dict(type="integer",minimum=1,maximum=3500)
shape = closed(depth=number,unit=dict(type="string",enum=["mm"]))
move = {"op":"move","from":["packet","length"],"path":["box","size"]}


def test_move():
    assert attempt(closed(box=closed(size=number)),move,{"packet":{"length":4}})=={"box":{"size":4}}


@pytest.mark.parametrize("raw",[{"packet":{"length":8,"extra":4}},{"packet":{"length":2},"box":{"size":4}},
                               {"packet":{"length":-1}},{"packet":{"length":True}},{"packet":None}])
def test_lossy_move(raw):
    assert not attempt(closed(box=closed(size=number)),move,raw)


def test_public_enum(monkeypatch):
    rule = {"op":"enum_alias","path":["finish"],"from":"glossy","to":"polished"}
    spec = closed(finish=dict(type="string",enum=["polished","dull"]))
    monkeypatch.setattr(get_settings(),"public_repair_symbols",())
    assert not attempt(spec,rule,{"finish":"glossy"})
    assert "polished" not in str(projection({"x-scap-repair":rule}))
    monkeypatch.setattr(get_settings(),"public_repair_symbols",("polished",))
    assert attempt(spec,rule,{"finish":"glossy"})=={"finish":"polished"}
    assert not attempt(spec,rule,{"finish":"rough"})
    assert not attempt(spec,dict(rule,to=["dull","polished"]),{"finish":"glossy"})


def test_explicit_units():
    rule = dict(op="unit_default",path=["depth"],unit="mm")
    assert attempt(shape,rule,{"depth":8})==dict(depth=8,unit="mm")
    assert not attempt(shape,rule,{"depth":8,"unit":"cm"})
    rule["op"]="convert_unit"
    assert attempt(shape,rule,{"depth":8,"unit":"cm"})==dict(depth=80,unit="mm")
    for v in ("g","CM",None,"km"):
        assert not attempt(shape,rule,{"depth":8,"unit":v})
    assert not attempt(shape,dict(rule,factor=2),dict(depth=8,unit="cm"))


def test_guards():
    for k in ("owner","tenant","credential","role","price"):
        assert not attempt(closed(**{k:number}),dict(move,path=[k]),{"packet":{"length":3}})
    assert not attempt(shape,dict(op="unit_default",unit="cm",path=["depth"]),{"depth":8})


def test_fixtures():
    names = {"body":["rackSlot"]}
    props = {"body":{"rack_slot":{"required":True}}}
    assert fixture("generate",names,props).candidates[0].changes[0]["rename_to"]=="rack_slot"
    assert not fixture("malformed",names,props).was_successful
    assert not fixture("abstain",names,props).candidates
    assert not fixture("generate",{"body":["rackSlot","rack-slot"]},props).candidates
    with pytest.raises(TimeoutError):
        fixture("outage",names,props)


def test_transfer():
    result = probes()
    assert result["exclusive"]["k"]==6 and result["blocked"]["k"]==66
    ep = Endpoint("a","b","c","d","e","f","g","h",())
    store = Evidence()
    assert not store.observe(ep,Contract({"request":closed(depth=number)},version="e"),
                             ExecutionData({}, {}, {"width":3}),"width","depth",422,{},[])
    assert not store.edges


@pytest.mark.parametrize("delay,failures,blocked",[(0,0,False),(2,1,True),(0,100,True)])
async def test_clock_reversal(monkeypatch,delay,failures,blocked):
    from datetime import datetime,timezone,timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from app.broker import resilience
    latest = SimpleNamespace(event_type="UPSTREAM_RESULT",detail={"retry_after":delay},
                             created_at=datetime.now(timezone.utc)+timedelta(seconds=2))
    monkeypatch.setattr(resilience,"history",AsyncMock(return_value=([latest],failures)))
    db = SimpleNamespace(scalar=AsyncMock(return_value=0))
    if blocked:
        with pytest.raises(HTTPException) as exc:
            await resilience.admission(db,{},"api","corr",retry=True)
        assert exc.value.status_code==503
    else:
        await resilience.admission(db,{},"api","corr",retry=True)
        db.scalar.assert_awaited_once()
