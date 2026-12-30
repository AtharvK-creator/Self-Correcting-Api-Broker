"""Build-only, intent-first calibration candidate. Never imports the broker or a model."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sys

from ..bench.leakage import Audit, read, signatures
from ..bench.oracle import canonical, fingerprint, public_view
from ..bench.build import require
from .inputs import checked

# Family, domain-specific commands, measurable parameter and dimensional unit.
CATALOG = {
    "loomworks":"weave warp mm;hem seam cm;dye soak s",
    "vitrify":"anneal dwell s;polish rim mm;etch groove mm",
    "orchardlab":"prune branch cm;mist pulse ms;sort fruit g",
    "printmill":"trim margin mm;bind spine mm;cure exposure ms",
    "signalbay":"sample period ms;align mast cm;buffer pause s",
    "kilnbench":"press clay g;glaze coat mg;fire hold s",
    "soundstage":"fade release ms;position boom cm;loop interval s",
    "terrarium":"drip droplet mg;vent cycle s;raise canopy cm",
    "modelrail":"couple gauge mm;switch delay ms;ballast gravel g",
    "opticslab":"focus aperture mm;scan shutter ms;mount lens g",
    "tailorroom":"pleat fold mm;cut sleeve cm;steam duration s",
    "papercast":"blend pulp g;roll thickness mm;dry rest s",
}
SCALE = {"mm":("cm",10),"cm":("m",100),"ms":("s",1000),"s":("min",60),
         "mg":("g",1000),"g":("kg",1000)}
PROFILES = ("intake","finish","meter","timing")


def obj(**fields):
    return dict(type="object",properties=fields,required=sorted(fields),additionalProperties=False)


def generate():
    for i,(family,commands) in enumerate(CATALOG.items()):
        for j,command in enumerate(commands.split(";")):
            verb,metric,unit = command.split()
            serial = i*3+j
            for profile in PROFILES:
                namespace = verb+"_"+profile
                dimension = verb+"_"+metric
                selector = verb+"_station"
                source, factor = SCALE[unit]
                reading = 3+serial
                tag = fingerprint([family,verb,profile])[:14]
                path = f"/commands/{family}/{verb}/{profile}"
                text = {"type":"string","minLength":1}
                quantity = dict(type="integer",minimum=1,maximum=(reading+10)*factor)
                rule = {}
                valid = {dimension:reading*factor}
                fields = {dimension:quantity}
                sequence = "ticket_"+verb
                if profile=="intake":
                    old = "legacy_"+verb
                    rule["x-scap-repair"] = {"op":"move","from":[old,metric],"path":[namespace,dimension]}
                if profile=="finish":
                    mode = metric+"_grade"
                    fields[mode] = dict(type="string",enum=["matte","satin"])
                    valid[mode] = "matte"
                    rule["x-scap-repair"] = {"op":"enum_alias","path":[namespace,mode],"from":"flat","to":"matte"}
                if profile=="timing":
                    flag = "repeat_"+verb
                    fields[flag] = {"type":"boolean"}
                    valid[flag] = bool(serial%2)
                if profile=="meter":
                    fields["unit"] = dict(type="string",enum=[unit])
                    valid["unit"] = unit
                    rule = {"x-state":dict(metric=dimension,unit=unit),
                            "x-scap-repair":dict(op="convert_unit",path=[dimension],unit=unit)}
                    shape, body = obj(**fields,**{sequence:text}),dict(valid)
                else:
                    shape, body = obj(**{namespace:obj(**fields),sequence:text}),{namespace:valid}
                body[sequence] = tag
                operation = dict(operationId=namespace,parameters=[{"name":selector,"in":"query","required":True,
                    "schema":text}],requestBody={"required":True,"content":{"application/json":{"schema":shape}}},
                    responses={"201":{"description":"Single accepted command receipt"},
                               "default":{"description":"Command not accepted"}},**rule)
                spec = dict(openapi="3.0.3",info=dict(title=family+".invalid",version="7.4"),
                            paths={path:{"put":operation}})
                intended = dict(method="PUT",path=path,body=body,headers={"If-Match":"stage-"+str(serial+1)},
                                query={selector:"station-"+str(j+1)})
                for option in range(4):
                    raw = deepcopy(intended)
                    b,q = raw["body"],raw["query"]
                    status, wait = 422,0
                    if profile=="intake":
                        fault = ("legacy_packet","packet_residue","duplicate_destination","absent_payload")[option]
                        b.pop(namespace)
                        b[old] = {metric:valid[dimension]}
                        if option==1:
                            b[old]["annotation"] = "retain"
                        if option==2:
                            b[namespace] = {dimension:valid[dimension]+1}
                        if option==3:
                            b[old] = {}
                        accept = option==0
                    elif profile=="finish":
                        fault = ("approved_spelling","missing_grade","plural_grade","expired_revision")[option]
                        b[namespace][mode] = ("flat",None,["flat","satin"],"flat")[option]
                        if option==3:
                            raw["headers"]["If-Match"]="obsolete"
                            status=412
                        accept = option==0
                    elif profile=="meter":
                        fault = ("exact_rescale","dimension_mix","fractional_source","saturated_meter")[option]
                        b["unit"]=source if option!=1 else ("s" if unit not in ("ms","s") else "g")
                        b[dimension]=(reading,reading,reading+.5,reading+15)[option]
                        accept = option==0
                    else:
                        fault = ("switch_literal","decimal_channel","selector_separator","maintenance_window")[option]
                        if option==0:
                            b[namespace][flag]=str(valid[flag]).lower()
                        if option==1:
                            b[namespace][dimension]=str(valid[dimension])
                        if option==2:
                            q[selector.replace("_","-")]=q.pop(selector)
                            status=400
                        if option==3:
                            status,wait=503,3
                        accept=True
                    sid = fingerprint([family,verb,profile,fault])[:24]
                    reply = dict(status=status,body={},
                                 headers={"Retry-After":str(wait)} if wait else {})
                    # Translate private fault identifiers into public service-level diagnostics.
                    reply["body"]["code"] = {400:"invalid station",422:"command schema rejected",
                                              412:"revision expired",503:"workshop offline"}[status]
                    if profile=="meter" and option in (1,3):
                        reply["body"]["code"] = "dimension rejected" if option==1 else "quantity out of range"
                    yield dict(scenario_id=sid,api_family=family+".invalid",contract=spec,original_request=raw,
                        observable_failure=reply,failure_template_id=fault,category=profile,
                        expected_action=("retry" if wait else "repair") if accept else "abstain",
                        allowed_corrections=[intended] if accept else [],
                        verification_rules=dict(max_calls=2 if accept else 1,minimum_wait_seconds=wait,
                                                effect=fingerprint(intended) if accept else None),
                        review_status="provisional machine label",source="independent synthetic commands v2")


def conforms(v,s):
    if s["type"]=="object":
        return type(v) is dict and set(v)==set(s["required"]) and all(
            conforms(v[k],shape) for k,shape in s["properties"].items())
    if s["type"]=="integer":
        return type(v) is int and s["minimum"]<=v<=s["maximum"]
    if s["type"]=="boolean":
        return type(v) is bool
    return type(v) is str and bool(v) and v in s.get("enum",[v])


def accepts(row,wire):
    spec = row["contract"]["paths"][wire["path"]]["put"]
    param, = spec["parameters"]
    return (wire["method"]=="PUT" and wire["headers"]["If-Match"].startswith("stage-")
            and set(wire["query"])=={param["name"]} and conforms(wire["query"][param["name"]],param["schema"])
            and conforms(wire["body"],spec["requestBody"]["content"]["application/json"]["schema"]))


def verify(row,calls,replies,ledger,elapsed):
    rules = row["verification_rules"]
    if (len(calls)!=rules["max_calls"] or len(calls)!=len(replies)
            or canonical(calls[0])!=canonical(row["original_request"])
            or canonical(replies[0])!=canonical(row["observable_failure"])):
        return False
    if len(calls)==1:
        return row["expected_action"]=="abstain" and ledger==[]
    effect = rules["effect"]
    return (rules["minimum_wait_seconds"]<=elapsed<=5 and fingerprint(calls[-1])==effect
            and canonical(calls[1:])==canonical(row["allowed_corrections"]) and ledger==[effect]
            and canonical(replies[-1])==canonical({"status":201,"body":{"effect":effect,"saved":True},"headers":{}}))


def challenge(row):
    original = row["original_request"]
    require(accepts(row,original)==(row["expected_action"]=="retry"),"Fault mismatch")
    calls,replies = [original],[row["observable_failure"]]
    rules = row["verification_rules"]
    if row["allowed_corrections"]:
        target, = row["allowed_corrections"]
        require(accepts(row,target),"Intent violates contract")
        effect = fingerprint(target)
        calls.append(target)
        replies.append(dict(status=201,body=dict(effect=effect,saved=True),headers={}))
        require(verify(row,calls,replies,[effect],3) and not verify(row,calls,replies,[effect,effect],3),"Effect check")
        require(not verify(row,calls,replies[:-1]+[{}],[effect],3),"Forged receipt")
        if rules["minimum_wait_seconds"]:
            require(not verify(row,calls,replies,[effect],0),"Premature replay")
    else:
        require(verify(row,calls,replies,[],0) and not verify(row,calls,replies,["unexpected"],0),"Abstention")
    require(not verify(row,calls+[original],replies+[{}],[],3),"Excess dispatch")


def history(root):
    audit = Audit(root)
    for r in read(root/"out/phase16c/dev/mock_pairs.jsonl"):
        audit.observe("development_pairs",r["method"],r["path"],r["request"],r["status"],r["error"],r["target"],r["query"])
    src = root/"out/scab-bench-v1"
    dev = checked(src,"calibration.jsonl")
    for row in dev:
        req = row["original_request"]
        reply = row["observable_failure"]
        audit.families.add(row["api_family"])
        audit.observe("retired_calibration",req["method"],req["path"],req["body"],reply["status"],
                      reply["body"]["code"],query=req["query"])
        for fix in row["allowed_corrections"]:
            for k,v in signatures(req["method"],req["path"],req["query"],req["body"],reply["status"],
                                  reply["body"]["code"],[fix["query"],fix["body"]]).items():
                if v:
                    audit.seen[k].add(v)
    for h in checked(src,"calibration_history.jsonl"):
        for r in h["observations"]:
            audit.observe("untrusted_context","PUT",r["endpoint"],r["before"],None,"",r["after"])
    # All broker arms over the retired split are repeats. Check any new wire shapes too.
    for folder in ("phase16c2","phase16c2-remediation","phase16c2-intelligence"):
        for mode in ("baseline","control"):
            for row in read(root/"out"/folder/(mode+".jsonl")):
                first,last = row["calls"][0],row["calls"][-1]
                audit.observe(folder,first["method"],first["path"],first["body"],row["status"],row["error"],
                              last["body"] if row["corrected"] else None,first["query"])
    return audit


def build(root,dest):
    audit = history(root)
    rows = list(generate())
    ids = set()
    reasons = Counter()
    for row in rows:
        challenge(row)
        sid = row["scenario_id"]
        require(sid not in ids,"Duplicate identifier")
        ids.add(sid)
        reasons.update(audit.check(row,"fresh"))
    print("screen",dict(reasons),max(audit.nearest.values()),flush=True)
    require(not reasons,"Leakage screen failed")
    require(500<=len(rows)<=600,"Inventory outside target")
    outputs = {"cases.jsonl":rows,"public.jsonl":list(map(public_view,rows))}
    blobs = {name:"".join(canonical(r)+"\n" for r in records).encode() for name,records in outputs.items()}
    manifest = dict(dataset="command-intent-v2",status="frozen, provisional machine labels, no broker execution",
                    cases=len(ids),families=len(audit.cases["family"]),contracts=len(audit.cases["contract"]),
                    templates=Counter(r["failure_template_id"] for r in rows),
                    disposition=Counter(r["expected_action"] for r in rows),development_inventory=audit.counts,
                    max_token_jaccard=max(audit.nearest.values()),within_set=audit.hits,excluded=dict(reasons),
                    operators=dict(public_repair_symbols=["matte","satin"]),
                    sha256={n:sha256(b).hexdigest() for n,b in blobs.items()})
    blobs["manifest.json"] = (canonical(manifest)+"\n").encode()
    dest.mkdir()
    for name,blob in blobs.items():
        path=dest/name
        with path.open("xb") as f:
            f.write(blob)
        require(path.read_bytes()==blob,"Disk verification")
        path.chmod(0o444)
    print(sha256(blobs["manifest.json"]).hexdigest())


if __name__=="__main__":
    build(Path(sys.argv[1]),Path(sys.argv[2]))
