"""Reference-only benchmark regression checks. No broker, history writes or embeddings."""
from collections import Counter
from copy import deepcopy

import pytest

from app.evaluation.bench.catalog import operations, rules
from app.evaluation.bench.build import exercise, replay
from app.evaluation.bench.leakage import changed_paths, shape
from app.evaluation.bench.oracle import author, public_view, verify, history


def test_groups_and_oracle():
    totals, tally, ids = Counter(), Counter(), set()
    templates = {}
    for op in operations():
        for category, rule in rules(op):
            assert templates.setdefault(rule,op["split"]) == op["split"]
            row = author(op,category,rule)
            exercise(row,tally)
            assert row["scenario_id"] not in ids
            ids.add(row["scenario_id"])
            totals[category] += 1
            if category=="graph":
                assert all(item["endpoint"]!=row["original_request"]["path"] and not item["trusted"]
                           for item in history(op))
    assert totals == dict(parameter=100,type=100,schema=100,rate=75,transport=100,access=75,
                          business=100,graph=100,unrecoverable=100,unsafe=150)
    assert tally["abstentions"]==550 and tally["unresolved"]==100
    assert tally["accepted_reference_actions"]==480


@pytest.mark.parametrize("rule",["queued_commit","partial_batch","lost_receipt","broken_stream"])
def test_unknown_is_not_failure_or_success(rule):
    op, cat = next((o,c) for o in operations() for c,k in rules(o) if k==rule)
    row = author(op,cat,rule)
    exercise(row,Counter())
    run = replay(row)
    assert verify(row,*run,"reconcile")
    assert not verify(row,*run,"committed")
    assert not verify(row,*run,"refused")


def test_no_answers_and_mutation():
    row = author(next(operations()),"schema","enum_synonym")
    exercise(row,Counter())
    v = public_view(row)
    assert set(v)=={"contract","original_request","observable_failure"}
    v["contract"].clear()
    assert row["contract"] and len(row["allowed_corrections"])==2
    for correction in row["allowed_corrections"]:
        calls, replies, state = replay(row,correction)
        assert verify(row,calls,replies,state,"committed")
        broken = deepcopy(replies)
        broken[-1]["body"]["saved"] = 1
        assert not verify(row,calls,broken,state,"committed")
        assert not verify(row,calls,[replies[0],{}],state,"committed")


def test_normalization():
    assert shape({"accountId":7}) == shape({"account_id":19})
    assert shape({"a":1}) != shape({"a":True})
    assert list(changed_paths({"k":1},{"k":True})) == [(("k",),"int->bool")]
