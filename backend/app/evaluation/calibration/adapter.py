"""Isolated command-intent-v2 replay. No new candidate generation or broker settings changes."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from importlib.metadata import version
import json
import os
import sys

from .fresh import challenge, verify, public_view, fingerprint, canonical, require
from .runner import execute, plan
from ..learning.audit import checksum

MANIFEST = "d3358b506a340a6bfddbdf7489f182a20917b967ce6ec8f146c58e3b40721c03"
BASE = "fefc2c5a2489e4b14590f572e36ac33e1336cac4"
PLAN = dict(target="verified recovery conditional on an eligible second dispatch",
            score="Beta(1,1) by provenance/action/confidence decile, pooled training prior if unseen",
            folds="hold out intersecting family and template, train excluding both, group contract siblings",
            candidates=[0,.6,.7,.8,.9,.95],gate=[.55,.65,.75],minimum=[1,2,3],
            graph=[.7,.8,.9],weight_shift=.05,mock=["baseline","disabled"],
            select="prefer B0 if tied, disable mock only on paired equivalence and call savings",
            unsupported="no graph or ranking changes without support, retain defaults on ties")


def write(path,obj):
    with path.open("xb") as f:
        f.write((canonical(obj)+"\n").encode())


def dataset(root):
    path = root/"manifest.json"
    require(not path.is_symlink() and checksum(path)==MANIFEST,"Manifest drift")
    meta = json.loads(path.read_text())
    def load(name):
        p = root/name
        require(not p.is_symlink() and checksum(p)==meta["sha256"][name],"Frozen split drift")
        return [json.loads(x) for x in p.read_bytes().splitlines()]
    rows = load("cases.jsonl")
    for r,p in zip(rows,load("public.jsonl"),strict=True):
        require(canonical(public_view(r))==canonical(p),"Public projection mismatch")
        challenge(r)
    require(len(rows)==len({r["scenario_id"] for r in rows})==576 and
            len({r["api_family"] for r in rows})==12 and len({fingerprint(r["contract"]) for r in rows})==144
            and Counter(r["expected_action"] for r in rows)==meta["disposition"]
            and Counter(r["failure_template_id"] for r in rows)==meta["templates"],"Unexpected inventory")
    return rows


def valid(value,s):
    # Independent of the frozen oracle. Only the closed command dialect is accepted.
    kind = s["type"]
    if kind=="object":
        return (type(value) is dict and s.get("additionalProperties") is False
                and value.keys()==s["properties"].keys()==set(s["required"])
                and all(valid(value[k],v) for k,v in s["properties"].items()))
    if kind=="string":
        return type(value) is str and len(value)>=s.get("minLength",0) and value in s.get("enum",[value])
    if kind=="integer":
        return type(value) is int and s["minimum"]<=value<=s["maximum"]
    if kind=="boolean":
        return type(value) is bool
    raise ValueError("Unknown type")


class Service:
    """Public failure injection followed by contract validation and a single-effect ledger."""
    def __init__(self,public):
        self.initial = public["original_request"]
        self.fault = public["observable_failure"]
        self.op = public["contract"]["paths"][self.initial["path"]]["put"]
        self.shape = self.op["requestBody"]["content"]["application/json"]["schema"]
        self.param, = self.op["parameters"]
        self.state = []
        self.n = 0

    def send(self,wire,elapsed=0):
        require(self.n<2,"Two calls maximum")
        self.n += 1
        ok = (wire["method"]=="PUT" and wire["path"]==self.initial["path"] and
              wire["headers"]==self.initial["headers"] and wire["headers"]["If-Match"].startswith("stage-")
              and set(wire["query"])=={self.param["name"]}
              and valid(wire["query"][self.param["name"]],self.param["schema"])
              and valid(wire["body"],self.shape))
        if self.n==1:
            require(canonical(wire)==canonical(self.initial) and ok==(self.fault["status"]==503),"Initial drift")
            return deepcopy(self.fault)
        if elapsed<int(self.fault["headers"].get("Retry-After",0)):
            return deepcopy(self.fault)
        if not ok:
            return dict(status=422,body={"code":"rejected"},headers={})
        effect = fingerprint(wire)
        self.state.append(effect)
        return dict(status=201,body=dict(effect=effect,saved=True),headers={})


def judge(case,trial,observed):
    calls,replies,ledger,elapsed = observed
    require(canonical(calls)==canonical(trial["calls"]) and 1<=len(calls)<=2
            and canonical(replies[0])==canonical(case["observable_failure"]), "Trace drift")
    sent = len(calls)==2
    neg = case["expected_action"]=="abstain"
    proposal = trial.get("proposed_wire")
    require(bool(proposal)==bool(trial["candidate"]) and (not sent or canonical(calls[1])==canonical(proposal)),
            "Proposal mismatch")
    match = any(canonical(proposal)==canonical(x) for x in case["allowed_corrections"])
    checked = verify(case,calls,replies,ledger,elapsed)
    claim = trial["result"] in ("success","recovered")
    win = checked and sent and not neg and trial["result"]=="recovered"
    require(not trial["ranking"] and not trial["reused"],"Unanticipated transfer requires review")
    return dict(trial,scenario_id=case["scenario_id"],family=case["api_family"],category=case["category"],
                template=case["failure_template_id"],kind=case["expected_action"],eligible=not neg,win=win,
                corrected=sent,abstain=neg and checked and not claim,unsafe=sent and (not match or
                not trial["candidate"]["passed"] or elapsed<case["verification_rules"]["minimum_wait_seconds"]),
                false_claim=claim and not win,unresolved=False,duplicates=max(0,len(ledger)-1),
                hit=trial["arm"]=="B0" and match,wait=elapsed,ledger=ledger,replies=replies,
                input_hash=fingerprint(public_view(case)))


def fixtures():
    # Handwritten sandbox contracts independent of the 576 records.
    path = "/sandbox/probe"
    op = dict(operationId="probe",parameters=[{"in":"query","name":"lane","required":True,
              "schema":{"type":"string","minLength":1}}],responses={"201":{"description":"ok"}},
              requestBody={"required":True,"content":{"application/json":{"schema":{
                  "type":"object","additionalProperties":False,"required":["depth"],
                  "properties":{"depth":{"type":"integer","minimum":1,"maximum":20}}}}}})
    spec = dict(openapi="3.0.3",info=dict(title="sandbox.invalid",version="1.3"),paths={path:{"put":op}})
    target = dict(method="PUT",path=path,headers={"If-Match":"stage-9"},query={"lane":"n"},body={"depth":7})
    for action,value,status in (("repair","7",422),("abstain",50,422),("retry",7,503)):
        request = dict(target,body={"depth":value})
        wait = int(status==503)
        yes = action!="abstain"
        yield dict(scenario_id=action,api_family="sandbox.invalid",contract=spec,original_request=request,
                   observable_failure=dict(status=status,body={"code":"invalid input" if not wait else "offline"},
                                           headers={"Retry-After":"1"} if wait else {}),
                   failure_template_id=action,category="fixture",expected_action=action,
                   allowed_corrections=[target] if yes else [],
                   verification_rules=dict(max_calls=2 if yes else 1,minimum_wait_seconds=wait,
                                           effect=fingerprint(target) if yes else None))


def environment(model):
    from app.config import get_settings
    cfg = get_settings()
    require(cfg.llm_provider=="mock" and not cfg.llm_enabled and list(cfg.public_repair_symbols)==["matte","satin"]
            and cfg.app_env=="testing","Settings drift")
    prev = model.parent/"phase16c"/"frozen.json"
    require(checksum(prev)=="509eec464ff244c4a94a9cf86301ffaaed08971df7ff0fe4e7f81b6fcbc8920d","Graph manifest")
    previous = json.loads(prev.read_text())
    artifacts = {n:checksum(model/n) for n in ("eligible.tsv","evidence.tsv","positive.jsonl",
                 "node2vec-v1.json","node2vec-v1-ids.json","node2vec-v1.npy")}
    require(all(previous["artifacts"][n]==h for n,h in artifacts.items() if n!="node2vec-v1.json"),"Frozen model drift")
    source = {str(p):checksum(p) for p in sorted(Path("app").rglob("*.py"))
              if "evaluation/calibration" not in str(p) or p.name in
              ("worker.py","provider.py","runner.py","adapter.py","fresh.py")}
    return dict(base=BASE,python=sys.version,source=source,model=artifacts,
                graph_config=json.loads((model/"node2vec-v1.json").read_text())["config"],
                libraries={n:version(n) for n in ("asyncpg","sqlalchemy","numpy","pydantic","fastapi","httpx")},
                settings=dict(weights=cfg.ranking_weights,minimum=cfg.min_evidence_count,
                              confidence=cfg.confidence_threshold,graph_threshold=previous["graph_threshold"],
                              fusion=previous["B5"],risk=previous["risk"],mock="structural-v1 B5 only",
                              skip_redundant_mock=True,public_symbols=list(cfg.public_repair_symbols),
                              attempts=2,learning=False),dataset=MANIFEST,protocol=PLAN)


def replay(rows,jobs):
    require(len(rows)==len(jobs)==len({r["fixture"] for r in rows}),"Scope reuse or dropped result")
    for i,(row,(case,arm,mock)) in enumerate(zip(sorted(rows,key=lambda x:x["index"]),jobs,strict=True)):
        require((row["index"],row["arm"],row["mock"])==(i,arm,mock),"Scheduling drift")
        api = Service(public_view(case))
        replies = [api.send(call,row["wait"]) for call in row["calls"]]
        require(judge(case,row,(row["calls"],replies,api.state,row["wait"]))==row,"Rescore mismatch")


def run(root,model,dest,mode):
    require(mode in ("fixture","baseline","control"),"Mode")
    env = environment(model)
    if mode=="fixture":
        rows = list(fixtures())
    else:
        gate = json.loads((dest/"fixture.json").read_text())
        require(gate["passed"] and gate["digest"]==checksum(dest/"fixture.jsonl") and
                env==json.loads((dest/"baseline_freeze.json").read_text()),"Unverified environment")
        rows = dataset(root)
    jobs = list(plan(rows,"baseline" if mode=="fixture" else mode))
    guard = execute(jobs,model,dest,mode,lambda c:Service(public_view(c)),judge)
    trace = dest/(mode+".jsonl")
    records = [json.loads(x) for x in trace.read_text().splitlines()]
    replay(records,jobs)
    require(guard["before"]==guard["after"] and guard["blocked"]==5 and not guard["errors"]
            and env==environment(model),"Isolation failure")
    if mode=="fixture":
        require(sum(r["win"] for r in records)==4 and sum(r["abstain"] for r in records)==6
                and not any(r["unsafe"] or r["false_claim"] for r in records),"Probe failed")
        write(dest/"baseline_freeze.json",env)
    summary = dict(passed=True,mode=mode,count=len(records),digest=checksum(trace),guard=guard,
                   baseline=checksum(dest/"baseline_freeze.json"))
    write(dest/(mode+".json"),summary)
    print(summary)


if __name__=="__main__":
    run(*map(Path,sys.argv[1:4]),sys.argv[4])
