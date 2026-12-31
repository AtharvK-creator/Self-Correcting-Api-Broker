"""Extract a bounded catalog projection. Never persist the uploaded document."""
import json
import re
from urllib.parse import unquote_plus, urlsplit

from app.registry.safe_spec import (
    CREDENTIAL, MASK, SENSITIVE, Invalid, References, array, base_url, field,
    inspect_tree, load, obj, require, safe_path,
)

METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"}
TYPES = {"object", "array", "boolean", "integer", "string", "number", "null"}


def schema(value):
    """Keep structural keywords and local pointers. Never inline a reference graph."""
    if isinstance(value, bool):
        return value
    out = {}
    for key, v in obj(value).items():
        if key == "$ref":
            out[key] = field(v, 1024)
        elif key == "type":
            types = v if isinstance(v, list) else [v]
            require(types and all(isinstance(t, str) and t in TYPES for t in types), "invalid_schema_type")
            out[key] = v
        elif key == "properties":
            out[key] = {field(k):schema(child) for k, child in obj(v).items()}
        elif key in ("items", "additionalProperties", "not"):
            out[key] = schema(v)
        elif key in ("oneOf", "allOf", "anyOf", "prefixItems"):
            out[key] = [schema(child) for child in array(v)]
        elif key == "required":
            out[key] = [field(name) for name in array(v)]
        elif key == "dependentRequired":
            out[key] = {field(trigger): [field(name) for name in array(names)]
                        for trigger, names in obj(v).items()}
        elif key == "x-scap-aliases":
            # A finite vocabulary of structural keys, never literal replacement values.
            from app.broker.declared import path_ok
            from app.failures.fingerprint import digest
            if isinstance(v, list) and 1 <= len(v) <= 16 and all(path_ok([s]) for s in v):
                out["alias_hashes"] = [digest(s) for s in v]
            else:
                out["unsupported"] = True
        elif key == "pattern":
            from app.broker.evidence import pattern_bounds
            if pattern_bounds(v) is None:
                out["unsupported"] = True
            else:
                out[key] = v
        elif key == "format":
            out[key] = field(v, 64)
            if out[key] != v:
                out["unsupported"] = True
        elif key in ("minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems"):
            require(type(v) in (int, float), "invalid_constraint")
            out[key] = v
        elif key == "enum":
            # Preserve equality checks without writing raw enum values into the catalog.
            from app.failures.fingerprint import digest
            out["enum_hashes"] = [digest(item) for item in array(v)]
        elif key == "nullable":
            require(isinstance(v, bool), "invalid_schema")
            out[key] = v
        elif key == "default" and v is False and value.get("x-scap-use-default") is True:
            out["default_false"] = True
        elif key == "x-scap-singleton" and v is True:
            out["singleton_allowed"] = True
        elif key not in ("description", "example", "examples", "title", "default", "x-scap-use-default"):
            out["unsupported"] = True
    return out


def content(value):
    return {field(mime):schema(obj(media).get("schema", {}))
            for mime, media in obj(value.get("content", {})).items()}


def parameter(name, location, kind="string", required=False):
    require(location in ("query", "header", "path", "cookie", "body"), "invalid_location")
    require(isinstance(required, bool), "invalid_required")
    return dict(name=field(name), location=location, data_type=field(kind, 64), is_required=required)


def operation(method, path, title, params, **snapshot):
    method = field(method, 16).upper()
    require(method in METHODS, "unsupported_method")
    require(len(params) <= 256, "too_many_parameters")
    return dict(method=method, path=safe_path(path), title=field(title, 256),
                parameters=params, schema=snapshot)


def server(servers, override):
    if override:
        return base_url(override)
    require(array(servers), "base_url_required")
    first = obj(servers[0])
    url = field(first.get("url"), 512)
    variables = obj(first.get("variables", {}))
    def replace(match):
        return field(obj(variables.get(match[1])).get("default"))
    return base_url(re.sub(r"\{([\w.-]+)\}", replace, url))


def measurement_projection(op, request):
    """Only carry a field name when the structured operation and closed schema agree."""
    from app.failures.fingerprint import digest, safe_field
    state = op.get("x-state")
    shape = request.get("application/json")
    if not isinstance(state, dict) or not isinstance(shape, dict) or shape.get("additionalProperties") is not False:
        return {}
    metric, unit = state.get("metric"), state.get("unit")
    if (not safe_field(metric) or metric == "unit" or not isinstance(unit, str)
            or not re.fullmatch(r"[A-Za-z]{1,16}", unit)
            or not {metric, "unit"} <= set(shape.get("required", []))):
        return {}
    props = shape.get("properties", {})
    scalar, symbol = props.get(metric), props.get("unit")
    if (isinstance(scalar, dict) and scalar.get("type") == "integer"
            and scalar.keys() <= {"type", "minimum", "maximum", "enum_hashes"}
            and symbol == {"type":"string", "enum_hashes":[digest(unit)]}):
        return {"measurement_field":metric}
    return {}


def openapi(doc, override, warnings):
    spec = field(doc.get("openapi"), 32)
    require(re.fullmatch(r"3\.\d+\.\d+", spec), "expected_openapi_3")
    refs = References(doc)
    info = obj(doc.get("info"))
    name, version = field(info.get("title")), field(info.get("version"), 64)
    components = obj(doc.get("components", {}))
    definitions = {field(k):schema(v) for k,v in obj(components.get("schemas", {})).items()}
    schemes = {}
    for key, item in obj(components.get("securitySchemes", {})).items():
        scheme = refs.resolve(item)
        schemes[field(key)] = {k:field(scheme[k]) for k in ("type","scheme","name","in") if k in scheme}
    if len(array(doc.get("servers", []))) > 1 and not override:
        warnings.add("Using the first declared server.")
    for path, raw in obj(doc.get("paths")).items():
        if path.startswith("x-"):
            continue
        item = refs.resolve(raw)
        for verb, value in item.items():
            if verb.upper() not in METHODS:
                require(verb in ("summary", "description", "parameters", "servers") or verb.startswith("x-"),
                        "unsupported_operation")
                continue
            op = obj(value)
            servers = op.get("servers", item.get("servers", doc.get("servers", [])))
            url, host = server(servers, override)
            params = {}
            for group in (item, op):
                for raw_param in array(group.get("parameters", [])):
                    p = refs.resolve(raw_param)
                    shape = schema(p.get("schema", {}))
                    kind = shape.get("type", "string") if isinstance(shape, dict) else "string"
                    param = parameter(p.get("name"), p.get("in"), kind if isinstance(kind,str) else "union",
                                      p.get("required", p.get("in") == "path"))
                    param["schema"] = shape
                    params[param["location"],param["name"]] = param
            body = refs.resolve(op.get("requestBody", {}))
            responses = {field(code, 32):content(refs.resolve(response))
                         for code, response in obj(op.get("responses", {})).items() if not code.startswith("x-")}
            security = [{field(k):[field(s) for s in array(scopes)] for k,scopes in obj(entry).items()}
                        for entry in array(op.get("security", doc.get("security", [])))]
            title = op.get("summary") or op.get("operationId") or verb.upper()
            request = content(body)
            from app.broker.declared import projection
            yield url, host, operation(verb, path, title, list(params.values()), request=request,
                                       body_required=body.get('required') is True, responses=responses, security=security,
                                       transform_projection=1, **measurement_projection(op, request), **projection(op))
    return dict(name=name, version=version, spec_version=spec, schemas=definitions, security_schemes=schemes)


def body_shape(value):
    if isinstance(value, dict):
        return {"type":"object", "properties":{field(k):body_shape(v) for k,v in value.items()}}
    if isinstance(value, list):
        return {"type":"array", "items":body_shape(value[0]) if value else {}}
    kind = {bool:"boolean", int:"integer", float:"number", str:"string", type(None):"null"}
    return {"type":kind[type(value)]}


def postman_body(body, params, warnings):
    mode = body.get("mode")
    if mode in ("formdata", "urlencoded"):
        props = {}
        for item in array(body.get(mode)):
            if not obj(item).get("disabled"):
                param = parameter(item.get("key"), "body")
                params.append(param)
                props[param["name"]] = {"type":"string"}
        return {"type":"object", "properties":props}
    if mode == "raw":
        raw = body.get("raw", "")
        require(isinstance(raw, str), "invalid_body")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            warnings.add("Non-JSON request bodies were omitted.")
            return {"type":"string"}
        if inspect_tree(data):
            warnings.add(MASK)
        return body_shape(data)
    if mode:
        warnings.add("Unsupported request bodies were omitted.")
    return {}


def postman(doc, override, warnings):
    info = obj(doc.get("info"))
    require(re.fullmatch(r"https?://schema\.getpostman\.com/json/collection/v2\.1\.0/collection\.json",
                         field(info.get("schema"), 256)), "expected_postman_2_1")
    name = field(info.get("name"))
    variables = {field(obj(v).get("key")):v.get("value") for v in array(doc.get("variable", []))}
    def items(group, folders, inherited):
        auth = group.get("auth") or inherited
        for item in array(group.get("item")):
            title = field(obj(item).get("name"), 256)
            if "item" in item:
                yield from items(item, folders+[title], auth)
                continue
            request = item.get("request")
            req = {"url":request, "method":"GET"} if isinstance(request, str) else obj(request)
            raw = req.get("url")
            url = {"raw":raw} if isinstance(raw, str) else obj(raw)
            target = url.get("raw")
            if not target:
                host = url.get("host")
                host = ".".join(host) if isinstance(host, list) else field(host, 253)
                path = url.get("path", [])
                path = "/".join(path) if isinstance(path, list) else field(path, 512)
                target = (str(url["protocol"])+"://" if "protocol" in url else "") + host
                if url.get("port"):
                    target += ":" + str(url["port"])
                target += "/" + path.lstrip("/")
            require(isinstance(target, str) and len(target) <= 8192, "invalid_url")
            leading = re.match(r"^\{\{([\w.-]+)\}\}", target)
            if leading:
                require(not SENSITIVE.search(leading[1]), "unsafe_variable")
                prefix = override or variables.get(leading[1])
                require(prefix, "base_url_required")
                target = base_url(prefix)[0] + target[leading.end():]
            require(not re.search(r"[\x00-\x20\\]",target.split("?")[0]), "unsafe_url")
            parts = urlsplit(target)
            if parts.netloc:
                base, host = base_url(parts.scheme+"://"+parts.netloc)
            else:
                require(override and target.startswith("/"), "base_url_required")
                base, host = base_url(override)
            path = re.sub(r"\{\{([\w.-]+)\}\}", r"{\1}", parts.path or "/")
            path = re.sub(r"/:([\w.-]+)", r"/{\1}", path)
            if CREDENTIAL.search(unquote_plus(parts.query)):
                warnings.add(MASK)
            params = []
            for key in re.findall(r"\{([\w.-]+)\}", path):
                params.append(parameter(key, "path", required=True))
            for pair in parts.query.split("&"):
                if pair:
                    params.append(parameter(unquote_plus(pair.split("=")[0]), "query"))
            for location, entries in [("query",url.get("query", [])), ("header",req.get("header", []))]:
                for entry in array(entries):
                    if not obj(entry).get("disabled"):
                        key = field(entry.get("key"))
                        if SENSITIVE.search(key):
                            warnings.add(MASK)
                        params.append(parameter(key, location))
            params = list({(p["location"],p["name"]):p for p in params}.values())
            shape = postman_body(obj(req.get("body") or {}), params, warnings)
            security = obj(req.get("auth") or auth or {}).get("type", "noauth")
            yield base, host, operation(req.get("method"), path, title, params, folders=folders,
                                        request=shape, authentication=field(security, 64))
    yield from items(doc, [], {})
    return dict(name=name, version="2.1.0", spec_version="2.1.0", schemas={}, security_schemes={})


def parse(data, kind, override=None):
    """Bound projected size too, since many operations may reuse the same inputs."""
    require(kind in ("openapi", "postman"), "unknown_format")
    doc, sensitive = load(data, allow_yaml=kind == "openapi")
    warnings = {MASK} if sensitive else set()
    if override:
        base_url(override)
    generator = (openapi if kind == "openapi" else postman)(doc, override, warnings)
    groups, seen = {}, set()
    size = 0
    try:
        while True:
            base, host, op = next(generator)
            size += len(json.dumps(op))
            require(size <= 8*1024*1024 and len(seen) < 2000, "catalog_limit")
            key = (base, op["method"], op["path"])
            if key in seen:
                warnings.add("Duplicate method/path entries were consolidated using the first request.")
                continue
            seen.add(key)
            groups.setdefault(base, {"base_url":base, "host":host, "operations":[]})["operations"].append(op)
    except StopIteration as end:
        meta = end.value
    except (TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise Invalid("invalid_document") from exc
    require(groups, "no_endpoints")
    require(len(groups) <= 50, "too_many_servers")
    for i, group in enumerate(groups.values(), 1):
        group["name"] = meta["name"] if len(groups) == 1 else meta["name"][:119] + f" ({i})"
    return dict(**meta, apis=list(groups.values()), warnings=sorted(warnings),
                endpoints_discovered=len(seen), schemas_parsed=len(meta["schemas"]))
