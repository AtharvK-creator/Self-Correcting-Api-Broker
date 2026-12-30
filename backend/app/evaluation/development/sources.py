"""Read-only adapters for the four supplied development artifacts. No extraction or URL resolution."""
from collections import Counter
import hashlib
import json
from pathlib import PurePosixPath
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import yaml

FILES = {
    "tools": "train.jsonl",
    "idea": "IDEA Dataset_ Inter-parameter DEpendencies in web Apis.xlsx",
    "schema": "JSON-Schema-Test-Suite-main.zip",
    "directory": "openapi-directory-main.zip",
}
MAX_MEMBER = 4 * 1024 ** 2
METHODS = {"get", "post", "patch", "put", "delete", "options", "head", "trace"}
SECRET = re.compile(r"passw|token|secret|credential|auth|session|signature|api.?key|cookie|private.?key", re.I)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def key(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def name(text):
    if isinstance(text, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]{0,47}", text) and not SECRET.search(text):
        return text
    return "field_" + key(text)[:16]


def member(z, info):
    path = PurePosixPath(info.filename)
    if path.is_absolute() or ".." in path.parts or "\\" in info.filename or info.flag_bits & 1:
        raise ValueError("unsafe member")
    if info.file_size > MAX_MEMBER:
        raise ValueError("member limit")
    with z.open(info) as src:
        data = src.read(MAX_MEMBER + 1)
    if len(data) > MAX_MEMBER or len(data) != info.file_size:
        raise ValueError("length")
    return data


def reject(loc, reason):
    return {"at": loc, "reject": reason}


def entry(loc, category, family, version, payload, near, **extra):
    return dict(at=loc, category=category, family=family, version=version, payload=payload,
                near=key([category, near]), **extra)


class DirectoryLoader(getattr(yaml, "CBaseLoader", yaml.BaseLoader)):
    """Only strings, mappings and lists. Do not instantiate YAML tags or resolve references."""
    def construct_mapping(self, node, deep=False):
        values = super().construct_mapping(node, deep)
        if len(values) != len(node.value):
            raise ValueError("duplicate key")
        return values


def operation(method, path, item, op):
    fields = []
    for group in (item.get("parameters", []), op.get("parameters", [])):
        if not isinstance(group, list):
            raise ValueError("parameters")
        for param in group:
            if not isinstance(param, dict):
                raise ValueError("parameter")
            if "$ref" in param:
                fields.append(["ref", key(param["$ref"])[:16]])
                continue
            schema = param.get("schema", param)
            kind = schema.get("type") if isinstance(schema, dict) else None
            fields.append([name(param.get("name")), name(param.get("in")),
                           name(kind) if kind else "unknown", param.get("required") == "true"])
    statuses = sorted(s for s in op.get("responses", {}) if re.fullmatch(r"[1-5][0-9X]{2}|default", s))
    # Retain structural path and schema identity without hosts, path literals, examples or descriptions.
    shape = re.sub(r"\{[^}]+\}", "{}", path)
    shape = re.sub(r"/v\d+([.]\d+)?(?=/|$)", "/v#", shape)
    return dict(method=method.upper(), route=key(shape), parameters=sorted(fields),
                request_body="requestBody" in op, responses=statuses)


def directory(path):
    with ZipFile(path) as z:
        for info in z.infolist():
            parts = PurePosixPath(info.filename).parts
            if len(parts) < 5 or parts[1] != "APIs" or parts[-1] not in ("openapi.yaml", "swagger.yaml"):
                continue
            loc = key(info.filename)
            if info.file_size > MAX_MEMBER:
                yield reject(loc, "member_limit")
                continue
            try:
                raw = member(z, info)
                doc = yaml.load(raw, Loader=DirectoryLoader)
                dialect = doc.get("swagger") or doc.get("openapi", "")
                if not re.fullmatch(r"2\.0|3\.[01]\.\d+", dialect):
                    yield reject(loc, "unsupported_dialect")
                    continue
                family = parts[2].lower()
                if not re.fullmatch(r"[a-z0-9_.-]{1,100}", family):
                    raise ValueError("provider")
                if not doc.get("paths"):
                    yield reject(loc, "no_paths")
                    continue
                ops = []
                for route, item in doc["paths"].items():
                    if not route.startswith("/") or not isinstance(item, dict):
                        continue
                    for method in sorted(METHODS.intersection(item)):
                        ops.append(operation(method, route, item, item[method]))
                if not ops:
                    yield reject(loc, "no_operations")
                    continue
                ops.sort(key=encode)
                features = [key([o["method"], o["route"]]) for o in ops]
                about = doc["info"]
                version = about.get("version")
                if not isinstance(version, str) or not version.strip():
                    yield reject(loc, "missing_version")
                    continue
                service = key(parts[2:-2])
                # Fingerprint the complete bounded projection even where operation lists exceed row limits.
                payload = dict(dialect=dialect, service=service, operations=len(ops), shape=key(ops),
                               methods=dict(Counter(o["method"] for o in ops)), license_declared=bool(about.get("license")))
                if any(len(encode(o)) > 60000 for o in ops):
                    yield reject(loc, "operation_limit")
                    continue
                yield entry(loc, "contract", family, key(version), payload, features, operations=ops,
                            raw=hashlib.sha256(raw).hexdigest())
            except (KeyError, ValueError, TypeError, AttributeError, RecursionError, yaml.YAMLError):
                yield reject(loc, "invalid_contract")


def tools(path):
    yield from tool_tasks(path, split="train")


def tool_tasks(path, *, split):
    """Share the bounded projection without admitting validation rows to development."""
    if split not in ("train", "dev"):
        raise ValueError("Unsupported ToolMisuseBench split")
    with path.open("rb") as stream:
        index = 0
        while line := stream.readline(65537):
            index += 1
            loc = str(index)
            if len(line) > 65536:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(65537)
                yield reject(loc, "line_limit")
                continue
            try:
                row = json.loads(line)
                if row.get("split") != split:
                    yield reject(loc, "not_development" if split == "train" else "not_validation")
                    continue
                if not row["fault_plan"]:
                    yield reject(loc, "no_fault_plan")
                    continue
                family = row["domain"]
                if family not in {"crud", "files", "retrieval", "scheduling"}:
                    raise ValueError
                schemas = {name(t["name"]): sorted(name(k) for k in t["properties"]) for t in row["tool_schemas"]}
                faults = []
                for fault in row["fault_plan"]:
                    trigger = fault["trigger"]
                    tool = name(trigger["on_tool"])
                    nth = trigger["on_nth_call"]
                    kind = fault["fault_type"]
                    if (tool not in schemas or type(nth) is not int or nth < 1 or
                            kind not in {"timeout", "rate_limit", "schema_drift", "authz", "adversarial_error"}):
                        raise ValueError
                    faults.append(dict(tool=tool, kind=kind, call=nth,
                                       severity=name(fault["severity"]),
                                       declared=name(fault["payload"]["recoverability"])
                                       if "recoverability" in fault["payload"] else None))
                payload = dict(faults=faults, fields=schemas, difficulty=name(row["difficulty"]))
                yield entry(loc, "failure", family, name(row["toolset_id"]), payload,
                            [family, [(f["tool"], f["kind"]) for f in faults]],
                            raw=key(row), source_id=key(row["task_id"]))
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                yield reject(loc, "invalid_task")


def xml(z, name_):
    data = member(z, z.getinfo(name_))
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("XML entity declarations prohibited")
    return ET.fromstring(data)


def idea(path):
    with ZipFile(path) as z:
        strings = ["".join(t.text or "" for t in i.findall(".//{*}t")) for i in xml(z, "xl/sharedStrings.xml")]
        sheets = xml(z, "xl/workbook.xml").findall(".//{*}sheet")
        links = {n.get("Id"): n.get("Target") for n in xml(z, "xl/_rels/workbook.xml.rels")}
        for sheet in sheets:
            ref = next(v for k, v in sheet.attrib.items() if k.endswith("}id"))
            target = links[ref]
            if not re.fullmatch(r"worksheets/sheet\d+\.xml", target):
                raise ValueError("Unexpected workbook layout")
            table = xml(z, "xl/" + target)
            rows = iter(table.findall(".//{*}row"))

            def values(r):
                out = {}
                for c in r.findall("{*}c"):
                    v = c.findtext("{*}v")
                    if v is not None:
                        out[c.get("r").rstrip("0123456789")] = strings[int(v)] if c.get("t") == "s" else v
                return out

            head = values(next(rows))
            if head.get("A") != "Operation" or head.get("H") != "Dependency representation":
                continue
            family = "idea-" + key(sheet.get("name"))[:16]
            for row in rows:
                r = values(row)
                if not r:
                    continue
                loc = target + "#" + row.get("r")
                try:
                    verb, endpoint = r["A"].strip().split(None, 1)
                    arity = float(r["J"])
                    if verb.lower() not in METHODS or not arity.is_integer() or not 2 <= arity <= 64:
                        raise ValueError
                    params = [name(re.sub(r"\([^)]*\)", "", s).strip()) for s in r["F"].split(",")]
                    formula = r["H"].strip()
                    if not re.fullmatch(r"[p0-9A-Z() <>!+=,.*\-&|/]{1,128}", formula):
                        formula = "opaque_" + key(formula)[:16]
                    payload = dict(method=verb.upper(), route=key(endpoint), fields=params, expression=formula,
                                   dependency=name(r["I"].replace("/ ", "_")), arity=int(arity))
                    yield entry(loc, "dependency", family, None, payload,
                                [family, payload["route"], sorted(params)], raw=key(r))
                except (ValueError, KeyError):
                    yield reject(loc, "invalid_dependency")


def kind(data):
    if isinstance(data, float) and data.is_integer():
        return "integer"
    return {type(None): "null", bool: "boolean", int: "integer", float: "number",
            list: "array", dict: "object", str: "string"}[type(data)]


def schema(path):
    # Only the user-designated conformance archive, never an external benchmark split.
    with ZipFile(path) as z:
        for info in z.infolist():
            parts = PurePosixPath(info.filename).parts
            if (len(parts) < 4 or parts[1:3] not in (("validation", "tests"), ("annotations", "tests"))
                    or not info.filename.endswith(".json")):
                continue
            file_id = key(info.filename)
            try:
                doc = json.loads(member(z, info))
                groups = doc["tests" if parts[1] == "validation" else "suite"]
            except (ValueError, KeyError, TypeError, RecursionError):
                yield reject(file_id, "invalid_group")
                continue
            for i, group in enumerate(groups):
                for j, test in enumerate(group["tests"]):
                    loc = f"{file_id}#{i}/{j}"
                    if parts[1] == "annotations":
                        yield reject(loc, "annotation_without_validity")
                        continue
                    try:
                        shape, data, label = group["schema"], test["data"], test["valid"]
                        if type(label) is not bool or not isinstance(shape, (bool, dict)):
                            raise ValueError
                        keywords = sorted(name(k.lstrip("$")) for k in shape) if isinstance(shape, dict) else []
                        primitive = shape["type"] if keywords == ["type"] and "type" in shape else None
                        if primitive not in ("object", "array", "string", "null", "integer", "number", "boolean"):
                            primitive = None
                        compatibility = group.get("compatibility")
                        if compatibility is not None and not re.fullmatch(r"[0-9,<=> ]{1,64}", compatibility):
                            raise ValueError("Invalid compatibility")
                        payload = dict(instance_type=kind(data), instance=key(data), schema_id=key(shape),
                                       compatibility=compatibility, float_literal=type(data) is float,
                                       keywords=keywords, valid=label, primitive=primitive,
                                       resources=bool(group.get("externalSchemas")))
                        yield entry(loc, "schema", "json-schema", None, payload,
                                    [key(shape), kind(data)], raw=key([shape, compatibility, test]))
                    except (ValueError, TypeError, KeyError, RecursionError):
                        yield reject(loc, "invalid_example")


ADAPTERS = {"directory": directory, "schema": schema, "tools": tools, "idea": idea}
