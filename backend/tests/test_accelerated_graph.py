from dataclasses import replace
from app.evaluation.accelerated.catalog import grant, number, operation, key
from app.evaluation.accelerated.worker import discover, Recipes


def test_scope_role_and_grant_are_mandatory():
    graph,_ = discover()
    dst = grant(0,"amend")
    assert graph.eligible(dst,"strokes")==[operation(0,"record")]
    for field in ("application","environment","principal","api","version","vocabulary","role","target","schema"):
        assert not graph.eligible(replace(dst,**{field:"other"}),"strokes")
    assert not graph.eligible(replace(dst,origins=()),"strokes")
    assert not graph.eligible(replace(dst,enabled=False),"strokes")


def test_verified_distinct_receipts_only():
    g = Recipes()
    src = grant(0,"record")
    before,after = {"strokes":8},{"picks":8}
    effect = key([src.operation,after])
    args = src,number(0),before,after,{"status":422,"error":"bad field"},{"status":201,"effect":effect}
    assert not g.observe(*args,[])
    assert not g.observe(*args,[effect,effect])
    for _ in range(3):
        assert g.observe(*args,[effect])
    assert not g.eligible(src,"strokes")
    other = {"picks":9}
    next_effect = key([src.operation,other])
    assert g.observe(src,number(0),{"strokes":9},other,{"status":422,"error":"invalid quantity"},
                     {"status":201,"effect":next_effect},[next_effect])
    assert not g.eligible(src,"strokes")
