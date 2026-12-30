"""Read-only Phase 16D compatibility audit. Never imports archive code or the broker."""
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/"docs/phase16d"
DEV = ROOT/"out/phase16a-verified"


def key(x):
    return sha256(json.dumps(x,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def digest(p):
    with p.open("rb") as f:
        h = sha256()
        for chunk in iter(lambda:f.read(1048576),b""):
            h.update(chunk)
        return h.hexdigest()


def check(ok):
    if not ok:
        raise ValueError("Unexpected inventory. Stop before issuing any evaluation jobs.")


def rows(p):
    with p.open("rb") as f:
        for line in f:
            check(len(line)<=1048576)
            yield json.loads(line)


def norm(s):
    s = re.sub(r"\b[and][td]\d+\b","<id>",s.lower())
    s = re.sub(r"(?<![a-z])(test_public|train|dev)(?![a-z])","<split>",s)
    return re.sub(r"\d+","#",s)


def words(s):
    return frozenset(re.findall("[a-z]+",norm(s)))


def record(prompt,family,structure,template,public):
    return dict(text=key(prompt),normalized=key([family,norm(prompt)]),family=family,
                structure=key(structure),template=key(template),public=key(public),tokens=words(prompt))


def tool(r):
    projected = {k:r[k] for k in ("instruction","budget","domain","difficulty","toolset_id",
                                   "tool_schemas","fault_plan","initial_state")}
    family = r["domain"]
    shape = [family,[(f["trigger"]["on_tool"],f["fault_type"]) for f in r["fault_plan"]]]
    template = [family,r["toolset_id"],r["difficulty"],r["tool_schemas"],r["fault_plan"],r["budget"]]
    return record(r["instruction"],family,shape,template,projected)


def episode(r):
    m = r["metadata"]
    shape = [m["domain"],m["fault"]]
    return record(r["prompt"],m["domain"],shape,shape+[m["payloadField"],m["staleField"]],
                  [r["prompt"],r["kind"],{k:v for k,v in m.items() if k not in ("taskSeed","split")}])


def tau(z,domain,split):
    path = "tau-bench-main/tau_bench/envs/"+domain+"/tasks"+split+".py"
    check(z.getinfo(path).file_size<2_000_000)
    tree = ast.parse(z.read(path))
    data = []
    for t in ast.walk(tree):
        if isinstance(t,ast.Call) and getattr(t.func,"id",None)=="Task":
            fields = {k.arg:k.value for k in t.keywords}
        elif isinstance(t,ast.Dict) and not split:
            fields = {getattr(k,"value",None):v for k,v in zip(t.keys,t.values)}
        else:
            continue
        if "instruction" not in fields:
            continue
        check("original_request" not in fields)
        prompt = ast.literal_eval(fields["instruction"])
        check(isinstance(prompt,str))
        data.append(record(prompt,domain,sorted(fields),[domain,norm(prompt)],[domain,prompt]))
    return data


def compare(items,reference):
    # Count affected rows, not pair multiplicities. Token comparisons use public text only.
    prior = defaultdict(set)
    for r in reference:
        for k,v in r.items():
            prior[k].add(v)
    matches = {k:sum(r[k] in prior[k] for r in items) for k in items[0] if k!="tokens"}
    within = {k:len(items)-len({r[k] for r in items}) for k in matches}
    idx = defaultdict(list)
    for tokens in prior["tokens"]:
        idx[len(tokens)].append(tokens)
    def similar(s):
        return any(5*len(s & t)>=4*len(s | t) for n,values in idx.items()
                   if 4*max(n,len(s))<=5*min(n,len(s)) for t in values if s and t)
    hits = {s:similar(s) for s in {r["tokens"] for r in items}}
    return dict(n=len(items),reference_n=len(reference),within_repeats=within,
                reference_matches=matches,token_jaccard_at_least_80=sum(hits[r["tokens"]] for r in items))


def run(folder):
    paths = [folder/n for n in ("test_public.jsonl","tool_errors.jsonl","tau-bench-main.zip",
                                  "train.jsonl","dev.jsonl","openapi-directory-main.zip")]
    paths.extend([DEV/"reserved.jsonl",DEV/"development.jsonl"])
    pins = {p.name:digest(p) for p in paths}
    manifest = json.loads((DEV/"manifest.json").read_text())
    check(pins["train.jsonl"]==manifest["inputs"]["tools"] and
          pins["dev.jsonl"]=="a5a2b49b28c66f01bdbac37966c00cca9c6a1027a6d4b5b3a8c1d1d359db27e3" and
          pins["openapi-directory-main.zip"]==manifest["inputs"]["directory"])
    inputs = list(rows(paths[0]))
    errors = list(rows(paths[1]))
    check(len(inputs)==1200 and len(errors)==40)
    check(all(r["split"]=="test_public" and set(r)==set(inputs[0]) for r in inputs))
    check(all(r["kind"]=="episode" and r["metadata"]["split"]=="public" and
              set(r)=={"id","kind","metadata","prompt","expected"} for r in errors))
    check(not set(inputs[0]) & {"method","path","original_request","contract","observable_failure"})
    check(all(not set(r["metadata"]) & {"method","path","original_request","contract"} for r in errors))
    train,dev = ([tool(r) for r in rows(p)] for p in paths[3:5])
    test = [tool(r) for r in inputs]
    ep = [episode(r) for r in errors]
    with ZipFile(paths[2]) as z:
        air,retail = (tau(z,d,"_test") for d in ("airline","retail"))
        previous = tau(z,"retail","_train")+tau(z,"retail","_dev")
        legacy = tau(z,"airline","")+tau(z,"retail","")
        check(len(air)==50 and len(retail)==115)
        license_line = z.read("tau-bench-main/LICENSE").splitlines()[0].decode()
    audit = dict(tool_vs_train=compare(test,train),tool_vs_dev=compare(test,dev),
                 episodes_vs_tool_prior=compare(ep,train+dev),
                 tau_vs_tool_prior=compare(air+retail,train+dev),
                 tau_vs_archive_train_dev=compare(air+retail,previous),
                 tau_vs_legacy_views=compare(air+retail,legacy),
                 cross_source_text=dict(episodes_vs_public=compare(ep,test)["reference_matches"]["text"],
                     tau_vs_others=compare(air+retail,test+ep)["reference_matches"]["text"]))
    check(all("original_request" not in r for r in rows(paths[6])))
    dev_contracts = [r for r in rows(paths[7]) if r["category"]=="contract"]
    families = {r["family"] for r in dev_contracts}
    ids = {r["id"] for r in dev_contracts}
    services = {r["payload"]["service"] for r in dev_contracts}
    versions = {(r["payload"]["service"],r["version"]) for r in dev_contracts}
    signatures = {r["near"] for r in dev_contracts}
    with ZipFile(paths[5]) as z:
        service = {key(n):key(PurePosixPath(n).parts[2:-2]) for n in z.namelist()}
    reserves = defaultdict(list)
    for r in rows(paths[6]):
        check(r["artifact"]==pins[paths[5].name] and r["at"] in service)
        reserves[r["partition"]].append(r)
    for name,group in reserves.items():
        audit[name]=dict(n=len(group),families=len({r["family"] for r in group}),
            repeated_id=len(group)-len({r["id"] for r in group}),
            repeated_structure=len(group)-len({r["near"] for r in group}),
            development_family=sum(r["family"] in families for r in group),
            development_id=sum(r["id"] in ids for r in group),
            development_structure=sum(r["near"] in signatures for r in group),
            development_service=sum(service[r["at"]] in services for r in group),
            development_service_version=sum((service[r["at"]],r["version"]) in versions for r in group))
    def excluded(n,reason,**details):
        return dict(original=n,accepted=0,rejected=n,quarantined=0,independent=0,
                    reason=reason,details=details)
    sources = dict(tool_public=excluded(len(test),"Agent goals and tool faults lack original broker request and independent replay oracle",
        domains=Counter(r["domain"] for r in inputs),fault_count=Counter(len(r["fault_plan"]) for r in inputs),
        distinct_ids=len({r["task_id"] for r in inputs})),
        tool_errors=excluded(len(ep),"Episode prompts and metadata lack wire, pinned contract and local receipt verifier",
        domains=Counter(r["metadata"]["domain"] for r in errors),faults=Counter(r["metadata"]["fault"] for r in errors),
        distinct_ids=len({r["id"] for r in errors})))
    for domain,items in (("airline",air),("retail",retail)):
        sources["tau_"+domain]=excluded(len(items),"Multi-action agent workflow without original failed HTTP request or broker-level oracle")
    for name in ("reserved_family","reserved_version"):
        sources[name]=excluded(len(reserves[name]),"Contract references without failed command, permitted edit or ledger evidence")
    sources["prior_final"]=excluded(0,"No additional independently frozen final command corpus located")
    check(not any(s["accepted"] for s in sources.values()))
    check(pins=={p.name:digest(p) for p in paths})
    return dict(sha256=pins,sources=sources,archive_license=license_line,
                outside_final=dict(previously_quarantined_contracts=len(reserves["quarantine_overlap"]),
                    tau_legacy_views=len(legacy),tau_archive_train_dev=len(previous))),audit


if __name__=="__main__":
    dest=Path(sys.argv[2])
    dest.mkdir(exist_ok=True,parents=True)
    report,leakage=run(Path(sys.argv[1]))
    for name,result in (("dataset_eligibility_report",report),("leakage_audit",leakage)):
        with (dest/(name+".json")).open("x") as f:
            json.dump(result,f,indent=2)
            f.write("\n")
