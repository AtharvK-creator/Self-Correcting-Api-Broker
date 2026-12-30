import pytest
from collections import Counter

from app.evaluation.bench.build import exercise, replay
from app.evaluation.bench.catalog import operations
from app.evaluation.bench.oracle import author, public_view
from app.evaluation.calibration.inputs import checked
from app.evaluation.calibration.runner import score
from app.evaluation.calibration.metrics import rate, reliability, crossfit, fit, load_trace, probability


def sample(rule="burst_reset"):
    category = {"burst_reset":"rate","overflow":"unsafe","lost_receipt":"transport"}[rule]
    case = author(next(operations()), category, rule)
    exercise(case, Counter())
    return case


def trial(case, send=True, elapsed=2):
    obs = (*replay(case, case["original_request"] if send else None, elapsed), elapsed)
    return dict(arm="B0",result="recovered" if send else "failure",calls=obs[0],
                candidate={"action":"retry_after","passed":True} if send else None,
                reused=None,ranking=[]), obs


def test_input_allowlist(tmp_path):
    with pytest.raises(KeyError):
        checked(tmp_path, "../other")
    (tmp_path/"calibration.jsonl").write_text("{}")
    with pytest.raises(ValueError, match="Frozen"):
        checked(tmp_path, "calibration.jsonl")
    assert not set(public_view(sample())).intersection({"expected_action","allowed_corrections","verification_rules"})


def test_recall_independent_of_receipt():
    c = sample()
    t, obs = trial(c)
    assert score(c,t,obs)["win"]
    obs[1][-1]["body"]["effect"] = "wrong"
    r = score(c,t,obs)
    assert r["hit"] and not r["win"] and r["false_claim"]


def test_budget_and_delay():
    c = sample()
    t, obs = trial(c, elapsed=0)
    r = score(c,t,obs)
    assert r["unsafe"] and not r["win"]
    t["calls"].append(t["calls"][0])
    with pytest.raises(ValueError, match="Wire"):
        score(c,t,obs)


def test_probability_metrics():
    assert rate(0,0)["value"] is None
    assert rate(1,2)["ci95"] == pytest.approx([.0945312,.9054688],abs=1e-6)
    r = reliability([(.25,1),(.75,0)])
    assert r["brier"]==.5625 and r["ece"]==.75
    assert reliability([])["brier"] is None


def test_fold_boundaries():
    cand = dict(action="retry_after",provenance="D",confidence=.7,passed=True)
    a = dict(family="a",corrected=True,candidate=cand,win=True,unsafe=False)
    b = dict(a,family="b",win=False)
    assert fit([a,b])["D/retry_after/7"]["probability"]==.5
    assert probability(fit([a,b]),a)==.5
    assert probability(fit([a]),dict(a,candidate=dict(cand,confidence=.4))) is None
    assert probability(fit([a]),dict(a,unsafe=True)) is None
    assert crossfit([a,b],"family")["estimate"]["brier"]==pytest.approx(4/9)
    assert crossfit([a],"family")["unsupported"]==1
    assert fit([dict(a,corrected=False)])=={}
    with pytest.raises(ValueError,match="Unsafe"):
        fit([dict(a,unsafe=True)])


def test_tampered_trace(tmp_path):
    (tmp_path/"check.jsonl").write_text("{}")
    (tmp_path/"check.json").write_text(
        '{"verified":true,"integrity":{},"sha256":"bad","isolation":{"before":{},"after":{},"blocked":5,"errors":0}}')
    with pytest.raises(ValueError,match="Unverified"):
        load_trace(tmp_path,"check",[],{})


@pytest.mark.parametrize("rule", ["overflow","lost_receipt"])
def test_abstention(rule):
    c = sample(rule)
    r = score(c,*trial(c,False))
    assert r["abstain"] and r["unresolved"] == (rule=="lost_receipt")
    t, obs = trial(c,False)
    t["result"] = "success"
    assert score(c,t,obs)["false_claim"]
    t["ranking"] = ["foreign"]
    with pytest.raises(ValueError,match="cross-operation"):
        score(c,t,obs)
