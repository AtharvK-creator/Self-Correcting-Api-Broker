"""Single-pass independent evaluation. No fitting or benchmark generation."""
from collections import Counter
from pathlib import Path
import json
import sys

from .adapter import environment
from .inputs import checked
from .runner import ARMS, execute, score
from ..bench.build import exercise, require, replay
from ..bench.oracle import author, canonical, fingerprint, public_view
from ..bench.service import service
from ..learning.audit import checksum


def fixture():
    op = dict(family="disposable.invalid", domain="sandbox", action="bundle", slot=0,
              version="8.7", metric="mass", unit="g", limit=500, start="draft",
              end="saved", layout="manifest")
    for category, fault in [("rate","burst_reset"), ("schema","derive_total"),
                            ("access","missing_grant"), ("business","partial_batch"),
                            ("transport","lost_receipt"), ("graph","versioned_code")]:
        case = author(op, category, fault)
        exercise(case, Counter())
        yield case


def inventory(root):
    manifest, = checked(root,"dataset_manifest.json")
    name = "independent_validation"
    def read(suffix):
        p = root/(name+suffix+".jsonl")
        require(not p.is_symlink() and checksum(p)==manifest["sha256"][p.name],"Split digest")
        return [json.loads(line) for line in p.read_bytes().splitlines()]
    cases, public, history = map(read, ("","_inputs","_history"))
    require(len(cases)==400==len({c["scenario_id"] for c in cases}),"Inventory")
    for field,label in [("category","categories"),("expected_action","actions"),
                        ("expected_business_outcome","outcomes")]:
        require(Counter(c[field] for c in cases)==manifest["partitions"][name][label],"Totals")
    require(len(history)==40 and {h["scenario_id"] for h in history}==
            {c["scenario_id"] for c in cases if c["category"]=="graph"} and
            all(h["partition"]==name and h["observations"] and
                all(o["trusted"] is False for o in h["observations"]) for h in history),"History")
    tally = Counter()
    for case, visible in zip(cases,public,strict=True):
        require(canonical(public_view(case))==canonical(visible),"Projection")
        before = fingerprint(case)
        exercise(case,tally)
        require(fingerprint(case)==before,"Oracle drift")
    return cases, dict(checks=tally,observations=sum(len(h["observations"]) for h in history),
                       hashes={k:v for k,v in manifest["sha256"].items() if k.startswith(name)})


def judge(case,trial,observed):
    result = score(case,trial,observed)
    calls,replies,state,elapsed = observed
    require(not trial["mock"] and not trial["invocations"],"Provider")
    return dict(result,action=case["expected_action"],pending=bool(state["pending"]),
                duplicate=len(state["ledger"])>1,commits=len(state["ledger"]),
                final_status=replies[-1]["status"],late=elapsed>5)


def run(root,model,dest,mode):
    require(mode in ("fixture","validation"),"Mode")
    lock = dict(source=checksum(Path(__file__)),protocol=checksum(dest/"evaluation_protocol.md"),
                config=checksum(dest/"frozen_configuration.json"),baseline=checksum(dest/"baseline_freeze.json"))
    require(lock["config"]=="d6845dfbad0d335b3b26eab4174f3dcae0e29ada7dccc84176ff21629a236a89"
            and lock["baseline"]=="5a5bb7d5ef88eb7f3c46ddc7a1079435640ed05138e1aa638a94531ae3d21138","Pins")
    env = environment(model)
    require(env==json.loads((dest/"baseline_freeze.json").read_text()),"Environment")
    config = json.loads((dest/"frozen_configuration.json").read_text())
    require(dict(env["settings"],mock="disabled")==config["settings"],"Configuration")
    if mode=="fixture":
        cases, audit = list(fixture()), {}
    else:
        gate = json.loads((dest/"fixture.json").read_text())
        require(lock==gate["lock"] and gate["count"]==36 and
                gate["digest"]==checksum(dest/"fixture.jsonl"),"Fixture gate")
        cases,audit = inventory(root)
    jobs = [(c,a,False) for i,c in enumerate(cases) for a in ARMS[i%6:]+ARMS[:i%6]]
    with (dest/(mode+".started")).open("x") as f:
        f.write(canonical(lock))
    guard = execute(jobs,model,dest,mode,lambda c:service(c["contract"],c["failure_template_id"]),judge)
    trace = dest/(mode+".jsonl")
    rows = [json.loads(s) for s in trace.read_text().splitlines()]
    require(len({r["fixture"] for r in rows})==len(rows)==len(jobs),"Scope")
    for r in rows:
        case,arm,_ = jobs[r["index"]]
        obs = replay(case,r["calls"][1] if len(r["calls"])==2 else None,r["wait"])
        require(arm==r["arm"] and judge(case,r,(*obs,r["wait"]))==r,"Rescore")
    require(guard["before"]==guard["after"] and guard["blocked"]==5 and not guard["errors"]
            and env==environment(model),"Isolation")
    if mode=="fixture":
        require(any(r["win"] for r in rows) and any(r["pending"] for r in rows)
                and any(r["abstain"] for r in rows) and not any(r["unsafe"] for r in rows),"Canary")
    summary = dict(lock=lock,count=len(rows),guard=guard,digest=checksum(trace),inventory=audit)
    (dest/(mode+".json")).write_text(canonical(summary))
    print(mode,len(rows),summary["digest"])


if __name__=="__main__":
    run(*map(Path,sys.argv[1:4]),sys.argv[4])
