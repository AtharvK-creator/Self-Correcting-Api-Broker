"""Pure fixture checks for fold isolation and paired configuration selection."""
from copy import deepcopy
from xml.etree import ElementTree
import pytest
from app.evaluation.calibration.score_fresh import disable_mock, grouped, diagram


def panel():
    return [dict(family=f,category=c,template=(c,t),path=(f,c,i),scenario_id=(f,c,i,t),
                 candidate={"provenance":"det","confidence":.75,"action":str(c),"passed":True},
                 corrected=True,unsafe=False,false_claim=False,abstain=False,win=True,duplicates=0,
                 input_hash="same",calls=[1,2],replies=[400,201],result="recovered",ledger=[1],invocations=1)
            for f in range(12) for c in range(4) for i in range(3) for t in range(4)]


def test_blocked_holdout():
    rows = panel()
    controls = [dict(r,invocations=0) for r in rows]
    result = grouped(rows,controls)
    assert result["held_once"]==576 and len(result["folds"])==48
    assert result["pooled_fallback"]==576
    assert result["pooled"]["bins"][0]["mean"]==pytest.approx(397/398)
    assert result["neutral"]["brier"]==.25
    assert ElementTree.fromstring(diagram("Reliability",result["grouped"])).tag.endswith("svg")


@pytest.mark.parametrize("key",["template","path","scenario_id"])
def test_reject_overlap(key):
    rows = panel()
    rows[0][key] = rows[-1][key]
    with pytest.raises(ValueError,match="overlap"):
        grouped(rows,rows)


def test_wire_and_receipt_equivalence():
    original = panel()[0]
    control = dict(deepcopy(original),invocations=0)
    assert disable_mock([(original,control)])
    assert not disable_mock([(control,control)])
    for key in ("calls","replies","ledger","candidate","input_hash","unsafe","result"):
        assert not disable_mock([(original,dict(control,**{key:None}))])
