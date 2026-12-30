"""Offline integrity check. Do not execute models, the broker, or the sealed splits."""
import ast
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .fresh import challenge, history, public_view, canonical, require
from ..bench.leakage import read


def verify(root):
    folder = root/"out/scab-clean-calibration-v2"
    path = folder/"manifest.json"
    require(not path.is_symlink() and sha256(path.read_bytes()).hexdigest()==
            "d3358b506a340a6bfddbdf7489f182a20917b967ce6ec8f146c58e3b40721c03","Unknown freeze")
    meta = json.loads(path.read_text())
    for name,expected in meta["sha256"].items():
        p = folder/name
        require(not p.is_symlink() and sha256(p.read_bytes()).hexdigest()==expected,"Freeze drift")
    audit = history(root)
    # Supplement projected records with request-like fixture literals in scoped test sources.
    # Do not run test modules or inspect split constructors.
    paths = [root/"backend/app/evaluation/calibration/transfer.py"]
    for directory in ("tests","tests_integration"):
        paths.extend(p for p in (root/"backend"/directory).glob("*.py")
                     if p.name not in ("test_phase16c1.py",))
    literals = set()
    for p in paths:
        tree = ast.parse(p.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node,ast.Constant) and type(node.value) is str and len(node.value)<=512:
                literals.add(node.value)
    extra = root/"out/phase16c2-intelligence-confirm"
    for name in ("baseline.jsonl","control.jsonl"):
        for r in read(extra/name):
            original,last = r["calls"][0],r["calls"][-1]
            audit.observe("confirm",original["method"],original["path"],original["body"],r["status"],
                          r["error"],last["body"] if r["corrected"] else None,original["query"])
    counts = Counter()
    corrections = Counter()
    ids = set()
    for row,visible in zip(read(folder/"cases.jsonl"),read(folder/"public.jsonl"),strict=True):
        require(canonical(public_view(row))==canonical(visible),"Answer leak or mismatch")
        require(row["scenario_id"] not in ids,"Repeat ID")
        ids.add(row["scenario_id"])
        require(row["original_request"]["path"] not in literals and row["api_family"] not in literals,
                "Existing fixture namespace")
        challenge(row)
        require(not audit.check(row,"fresh"),"Development collision")
        counts[row["failure_template_id"]]+=1
        corrections[row["expected_action"]]+=1
    require(counts==meta["templates"] and corrections==meta["disposition"]
            and len(ids)==meta["cases"],"Inventory mismatch")
    print(dict(verified=len(ids),test_sources=len(paths),extra_traces=audit.counts["confirm"],
               highest_similarity=max(audit.nearest.values())))


if __name__=="__main__":
    verify(Path(sys.argv[1]))
