from copy import deepcopy

import pytest

from app.evaluation.calibration.adapter import Service, fixtures, public_view, judge, challenge, dataset


@pytest.mark.parametrize("case",list(fixtures()),ids=lambda x:x["expected_action"])
def test_independent_service(case):
    challenge(case)
    visible = public_view(case)
    assert set(visible)=={"contract","original_request","observable_failure"}
    a,b = Service(visible),Service(visible)
    calls = [case["original_request"],*case["allowed_corrections"]]
    replies = [a.send(call,1) for call in calls]
    yes = len(calls)==2
    trial = dict(arm="B0",calls=calls,result="recovered" if yes else "failure",
                 candidate={"passed":True} if yes else None,proposed_wire=calls[-1] if yes else None,
                 ranking=[],reused=None)
    obs = (calls,replies,a.state,1)
    result = judge(case,trial,obs)
    assert result["win"]==yes and result["abstain"]!=yes and not b.state
    if yes:
        assert judge(case,trial,(calls,replies,a.state*2,1))["false_claim"]
        fake = deepcopy(replies)
        fake[-1]["body"]["effect"]="bad"
        invalid = judge(case,trial,(calls,fake,a.state,1))
        assert invalid["hit"] and invalid["false_claim"] and not invalid["win"]
        with pytest.raises(ValueError):
            a.send(calls[-1],1)


def test_early_replay_and_unauthorized_change():
    case = list(fixtures())[-1]
    for field,value in (("path","/elsewhere"),("headers",{}),("body",{"depth":True})):
        api = Service(public_view(case))
        api.send(case["original_request"])
        assert api.send(dict(case["original_request"],**{field:value}),2)["status"]==422
        assert not api.state
    api = Service(public_view(case))
    assert api.send(case["original_request"])==api.send(case["original_request"],.5)
    assert api.state==[]


def test_wrong_manifest(tmp_path):
    (tmp_path/"manifest.json").write_text("{}")
    with pytest.raises(ValueError,match="Manifest"):
        dataset(tmp_path)
