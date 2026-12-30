"""Bounded operation-level x-scap-repair. No source values in stored recipes."""
from copy import deepcopy
import re

from app.failures.fingerprint import digest, safe_field
from .transforms import BLOCK

# Canonical factors within a dimension. Never accept an arbitrary multiplier.
UNITS = {"mm":("length",1),"cm":("length",10),"m":("length",1000),"km":("length",1000000),
         "ms":("time",1),"s":("time",1000),"min":("time",60000),"h":("time",3600000),
         "mg":("mass",1),"g":("mass",1000),"kg":("mass",1000000)}
EXCLUDE = re.compile("principal|tenant|identity|price|balance|amount|billing|currency|user|privilege|policy",re.I)


def path_ok(path):
    return (isinstance(path,list) and 1<=len(path)<=6 and all(
        safe_field(k) and not BLOCK.search(k) and not EXCLUDE.search(k) for k in path))


def projection(op):
    if "x-scap-repair" not in op:
        return {}
    invalid = {"repair":{"op":"unsupported"}}
    rule = op["x-scap-repair"]
    if not isinstance(rule,dict) or not path_ok(rule.get("path")):
        return invalid
    kind = rule.get("op")
    extra = rule.keys()-{"op","path"}
    if kind=="move" and extra=={"from"} and path_ok(rule["from"]):
        return {"repair":rule}
    if kind=="enum_alias" and extra=={"from","to"} and all(
            isinstance(rule[k],str) and re.fullmatch("[a-zA-Z][a-zA-Z_-]{0,31}",rule[k])
            for k in ("from","to")):
        return {"repair":dict(op=kind,path=rule["path"],source=digest(rule["from"]),target=digest(rule["to"]))}
    if kind in ("unit_default","convert_unit") and extra=={"unit"} and isinstance(rule["unit"],str) and rule["unit"] in UNITS:
        return {"repair":dict(op=kind,path=rule["path"],symbol=digest(rule["unit"]))}
    return invalid


def apply(contract,data):
    from app.config import get_settings
    from .contracts import ExecutionData, _canonical_integer
    rule = contract.snapshot["repair"]
    if rule["op"]=="unsupported" or contract.request_valid(data):
        return [],None
    kind, path = rule["op"], rule["path"]
    root = contract.body_schema()
    def check_schema(spec, depth=0):
        if (depth>6 or not isinstance(spec,dict) or spec.keys()-{
                "type","required","additionalProperties","properties","minimum","maximum","minLength","maxLength","enum_hashes"}):
            return False
        if spec.get("type")=="object":
            return spec.get("additionalProperties") is False and all(
                check_schema(v,depth+1) for v in spec.get("properties",{}).values())
        return spec.get("type") in ("string","integer","boolean")
    if not check_schema(root) or not path_ok(path):
        return [],None
    spec = root
    for k in path:
        if k not in spec.get("required",[]):
            return [],None
        spec = spec["properties"][k]
    if spec["type"]=="object":
        return [],None
    body = deepcopy(data.body)
    target = body
    for k in path[:-1]:
        target = target.setdefault(k,{})
    key = path[-1]
    if kind=="move":
        source = rule["from"]
        if (not path_ok(source) or source[0] in root["properties"] or key in target):
            return [],None
        value = body.pop(source[0])
        for k in source[1:]:
            if not isinstance(value,dict) or set(value)!={k}:
                return [],None
            value = value[k]
        target[key] = value
    elif kind=="enum_alias":
        if (spec["type"]!="string" or type(target.get(key)) is not str
                or digest(target[key])!=rule["source"] or contract.valid(target[key],spec)
                or rule["target"] not in spec.get("enum_hashes",[])):
            return [],None
        # Operator-provided public symbols only. The uploaded spec cannot add to this vocabulary.
        target[key], = [s for s in get_settings().public_repair_symbols if digest(s)==rule["target"]]
    elif kind in ("unit_default","convert_unit"):
        if len(path)!=1 or key!=contract.snapshot.get("measurement_field"):
            return [],None
        symbol, = [s for s in UNITS if digest(s)==rule["symbol"]]
        if root["properties"]["unit"].get("enum_hashes") != [digest(symbol)]:
            return [],None
        if type(body.get(key)) is not int:
            return [],None
        if kind=="unit_default":
            if "unit" in body:
                return [],None
        else:
            old = body["unit"]
            dimension, factor = UNITS[old]
            if dimension!=UNITS[symbol][0] or old==symbol:
                return [],None
            number = _canonical_integer(str(body[key]))
            converted, remainder = divmod(number*factor,UNITS[symbol][1])
            if remainder:
                return [],None
            body[key] = _canonical_integer(str(converted))
        body["unit"] = symbol
    else:
        return [],None
    fixed = ExecutionData(data.headers,data.query_params,body)
    if not contract.request_valid(fixed):
        return [],None
    return [dict(location="body",path=path,op=kind)],fixed
