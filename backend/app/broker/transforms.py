"""Single, reversible JSON edits. Persist paths and operators only, never a value."""
from datetime import datetime
import re

from app.failures.fingerprint import digest, safe_field

BLOCK = re.compile("host|url|uri|redirect|role|permission|scope|admin|tls|credential|consent|privilege|access|security|verify|payment|account|owner", re.I)
OPERATORS = {"integer", "boolean", "utc", "time", "date", "singleton", "default",
             "unbox_integer", "strip_matching_unit", "move", "enum_alias", "unit_default", "convert_unit",
             "declared_alias"}


def supported(edits):
    from .declared import EXCLUDE
    if not isinstance(edits, list) or len(edits) != 1 or not isinstance(edits[0], dict):
        return False
    edit = edits[0]
    path = edit.get("path")
    return (set(edit) == {"location", "path", "op"} and edit["location"] == "body"
            and isinstance(edit["op"], str) and edit["op"] in OPERATORS
            and isinstance(path, list) and 1 <= len(path) <= 6
            and all((i > 0 and k == "[]") or (safe_field(k) and not BLOCK.search(k)
                    and ("[]" not in path or not EXCLUDE.search(k)))
                    for i,k in enumerate(path)))


def object_intersection(contract, schema):
    """Construct a traversal view. The original allOf remains authoritative for validation."""
    branches = schema["allOf"]
    if not isinstance(branches,list) or not 1 <= len(branches) <= 16:
        raise ValueError("Composition budget")
    props, required, dependencies = {}, set(), {}
    closed = False
    typed = False
    for part in [{k:v for k,v in schema.items() if k!="allOf"}, *branches]:
        if isinstance(part,dict) and set(part)=={"$ref"}:
            part = contract.resolve(part)
        if (not isinstance(part,dict) or part.keys()-{"type","properties","required",
                "additionalProperties","dependentRequired"} or part.get("type","object")!="object"
                or not isinstance(part.get("additionalProperties",True),bool)):
            raise ValueError("Unsupported intersection")
        typed |= part.get("type")=="object"
        closed |= part.get("additionalProperties") is False
        required.update(part.get("required",[]))
        for name, child in part.get("properties",{}).items():
            if name in props and props[name]!=child:
                raise ValueError("Conflicting declarations")
            props[name] = child
        for trigger,names in part.get("dependentRequired",{}).items():
            dependencies.setdefault(trigger,set()).update(names)
    if not typed:
        raise ValueError("No declared object")
    return dict(type="object", properties=props, required=required, dependentRequired=dependencies,
                additionalProperties=not closed)


def remap(value, schema, path, changes):
    from .declared import path_ok
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    for trigger,names in schema.get("dependentRequired",{}).items():
        if trigger in value:
            required.update(names)
    unknown = value.keys()-props.keys()
    if not unknown:
        return value
    if len(unknown)!=1 or schema.get("additionalProperties") is not False:
        raise ValueError("Undeclared input")
    source, = unknown
    if not path_ok([source]) or type(value[source]) not in (str,int,bool):
        raise ValueError("Unsafe alias")
    alias = digest(source)
    target, = [name for name,child in props.items()
               if isinstance(child,dict) and alias in child.get("alias_hashes",[])]
    fields = [k for k in path if k!="[]"]+[target]
    if target in value or target not in required or not path_ok(fields):
        raise ValueError("Unsafe or optional destination")
    changes.append(dict(location="body", path=path+[target], op="declared_alias"))
    result = dict(value)
    result[target] = result.pop(source)
    return result


def temporal(value, fmt):
    if fmt == "time" and re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2} UTC", value):
        return "time", datetime.strptime(value, "%H:%M:%S UTC").time().isoformat() + "Z"
    if fmt == "date" and re.fullmatch(r"[0-9]{4}/[0-9]{2}/[0-9]{2}", value):
        return "date", datetime.strptime(value, "%Y/%m/%d").date().isoformat()
    if fmt == "date-time" and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}( UTC|\+00:00)", value):
        normalized = value.removesuffix(" UTC").removesuffix("+00:00").replace(" ", "T") + "Z"
        if normalized != value:
            return "utc", datetime.fromisoformat(normalized).isoformat().replace("+00:00", "Z")
    raise ValueError("Unknown or ambiguous time")


def proposal(contract, data):
    from .contracts import ExecutionData, _canonical_integer
    if (contract.ambiguous or not contract.version or type(data.body) is not dict
            or contract.snapshot.get("transform_projection") != 1):
        return [], None
    raw = contract.snapshot.get("request", {})
    if "responses" in contract.snapshot and isinstance(raw, dict):
        raw = raw.get("application/json")
    if isinstance(raw,dict) and "$ref" in raw and len(raw)>1:
        return [], None
    if "repair" in contract.snapshot:
        from .declared import apply
        try:
            return apply(contract,data)
        except (KeyError,ValueError,TypeError,AttributeError,OverflowError,RecursionError):
            return [],None
    changes = []
    remaining = 1024

    def visit(value, schema, path):
        nonlocal remaining
        remaining -= 1
        if isinstance(schema,dict) and set(schema)=={"$ref"}:
            schema = contract.resolve(schema)
        if isinstance(schema,dict) and "allOf" in schema:
            schema = object_intersection(contract,schema)
        if (remaining < 0 or len(path) > 6 or not isinstance(schema, dict)
                or schema.keys() & {"unsupported", "pattern", "oneOf", "anyOf", "allOf", "not", "$ref", "prefixItems"}):
            raise ValueError("Unsupported schema")
        kind = schema.get("type")
        fmt = schema.get("format")
        if kind == "object" and isinstance(value, dict):
            props = schema.get("properties", {})
            if "[]" in props:
                raise ValueError("Reserved array marker")
            value = remap(value, schema, path, changes)
            result = {k: visit(v, props[k], path+[k]) for k, v in value.items()}
            for k in set(schema.get("required", [])) - value.keys():
                child = props.get(k)
                # Only an explicitly opted-in display flag, never business or security fields.
                if (k not in ("include_meta", "pretty_print") or not isinstance(child, dict)
                        or child.get("type") != "boolean" or not child.get("default_false")
                        or child.keys() - {"type", "default_false", "enum_hashes"}):
                    raise ValueError("No permitted default")
                result[k] = False
                changes.append(dict(location="body", path=path+[k], op="default"))
            return result
        if kind == "array" and fmt is None and type(value) is list:
            if len(value)>remaining or not isinstance(schema.get("items"),dict):
                raise ValueError("Array traversal budget")
            # Recompute the unique edit against the current wire before every dispatch.
            # Recipes store neither concrete indices nor values.
            return [visit(item,schema["items"],path+["[]"]) for item in value]
        if kind == "string" and type(value) is str and fmt == "time":
            op, result = temporal(value, fmt)
        elif kind == "string" and type(value) is str and fmt in ("date", "date-time"):
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}" + (r"T[0-9]{2}:[0-9]{2}:[0-9]{2}Z" if fmt == "date-time" else ""), value):
                datetime.fromisoformat(value)
                return value
            op, result = temporal(value, fmt)
        elif (kind == "integer" and path == [contract.snapshot.get("measurement_field")]
              and type(value) in (list, str)):
            # Never infer a unit, convert scales, flatten multiple samples or parse prose.
            unit = data.body.get("unit")
            if not isinstance(unit, str) or not re.fullmatch(r"[A-Za-z]{1,16}", unit):
                raise ValueError("Missing measurement context")
            if type(value) is list and len(value) == 1 and type(value[0]) is int:
                op, result = "unbox_integer", _canonical_integer(str(value[0]))
            elif type(value) is str and value.endswith(" " + unit):
                op, result = "strip_matching_unit", _canonical_integer(value[:-len(unit)-1])
            else:
                raise ValueError("Ambiguous measurement")
        elif kind == "integer" and len(path) > 1 and type(value) is str and fmt in (None, "int32", "int64"):
            op, result = "integer", _canonical_integer(value)
            if fmt == "int32" and not -2**31 <= result < 2**31:
                raise ValueError("Integer overflow")
        elif kind == "boolean" and fmt is None and type(value) is str and value in ("true", "false"):
            op, result = "boolean", value == "true"
        elif kind == "array" and fmt is None and type(value) in (int, bool, str):
            item = schema.get("items")
            if (not isinstance(item, dict) or item.keys() - {"type", "minimum", "maximum", "enum_hashes"}
                    or item.get("type") not in ("integer", "boolean", "string")
                    or not contract.valid(value, item) or not schema.get("singleton_allowed")):
                raise ValueError("No singleton permission")
            op, result = "singleton", [value]
        else:
            if (kind not in ("boolean", "integer", "number", "string") or fmt is not None
                    or not contract.valid(value, schema)):
                raise ValueError("Unsupported sibling")
            return value
        changes.append(dict(location="body", path=path, op=op))
        return result

    try:
        body = visit(data.body, contract.body_schema(), [])
        fixed = ExecutionData(data.headers, data.query_params, body)
        if supported(changes) and contract.request_valid(fixed):
            return changes, fixed
    except (ValueError, TypeError, OverflowError, AttributeError, RecursionError):
        pass
    return [], None
