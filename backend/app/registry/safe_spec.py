"""Offline input validation. No URL fetchers, YAML constructors or script runners."""
import ipaddress
import json
import math
import re
from urllib.parse import unquote, urlsplit

import yaml

MAX_BYTES = 5 * 1024 * 1024
MAX_DEPTH = 20
MAX_ITEMS = 50000
MASK = "[REDACTED_IMPORT_SECRET]"
SENSITIVE = re.compile(r"authorization|api[-_ ]?key|password|passwd|secret|token|private[-_ ]?key|cookie|credential", re.I)
CREDENTIAL = re.compile(
    r"\b(?:basic|bearer)\s+\S+|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?:authorization|api[-_ ]?key|password|secret|token|cookie)\s*[:=]\s*\S+|"
    r"(?:gh[pousr]_|sk-|AKIA|xox[baprs]-)[a-zA-Z0-9_-]{8,}|eyJ[\w-]+\.[\w-]+\.[\w-]+", re.I)


class Invalid(Exception):
    def __init__(self, code, path=None):
        self.detail = {"code": code}
        if path:
            self.detail["path"] = MASK if CREDENTIAL.search(path) else path[:1024]
        super().__init__(code)


def require(valid, code="invalid_document"):
    if not valid:
        raise Invalid(code)


def obj(value):
    require(isinstance(value, dict), "expected_object")
    return value


def array(value):
    require(isinstance(value, list), "expected_array")
    return value


def field(value, size=128):
    require(isinstance(value, str) and 0 < len(value.strip()) <= size, "invalid_field")
    return MASK if CREDENTIAL.search(value) else value.strip()


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(isinstance(key, (str, int)), "invalid_key")
        key = str(key)
        require(key not in result, "duplicate_key")
        result[key] = value
    return result


class LimitedLoader(yaml.SafeLoader):
    """Use SafeLoader's data constructors with pre-construction resource limits."""
    level = count = 0

    def compose_node(self, parent, index):
        ev = self.peek_event()
        require(not getattr(ev, "anchor", None) and not getattr(ev, "tag", None), "yaml_alias_or_tag")
        self.count += 1
        require(self.count <= MAX_ITEMS * 2, "too_many_items")
        self.level += 1
        require(self.level <= MAX_DEPTH + 1, "max_depth")
        node = super().compose_node(parent, index)
        self.level -= 1
        return node

    def construct_mapping(self, node, deep=False):
        return unique((self.construct_scalar(k), self.construct_object(v, deep=deep))
                      for k, v in node.value)


def inspect_tree(value, depth=0, budget=None):
    if budget is None:
        budget = [MAX_ITEMS]
    budget[0] -= 1
    require(budget[0] >= 0, "too_many_items")
    if isinstance(value, (dict, list)):
        require(depth < MAX_DEPTH, "max_depth")
        entries = value.items() if isinstance(value, dict) else enumerate(value)
        sensitive = False
        for key, child in entries:
            if isinstance(key, str):
                require(len(key) <= 1024 and "\x00" not in key, "invalid_key")
                key.encode("utf-8")
                sensitive |= bool(SENSITIVE.search(key) or CREDENTIAL.search(key))
            sensitive |= inspect_tree(child, depth + 1, budget)
        return sensitive
    if isinstance(value, str):
        require("\x00" not in value, "invalid_string")
        value.encode("utf-8")
        return bool(CREDENTIAL.search(value) or SENSITIVE.fullmatch(value))
    require(value is None or isinstance(value, (int, float, bool)), "invalid_scalar")
    require(not isinstance(value, float) or math.isfinite(value), "invalid_number")
    return False


def load(data, *, allow_yaml):
    require(len(data) <= MAX_BYTES, "file_too_large")
    try:
        source = data.decode("utf-8-sig")
        if not allow_yaml or source.lstrip().startswith(("{", "[")):
            doc = json.loads(source, object_pairs_hook=unique)
        else:
            loader = LimitedLoader(source)
            try:
                doc = loader.get_single_data()
            finally:
                loader.dispose()
        return obj(doc), inspect_tree(doc)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise Invalid("invalid_syntax") from exc


class References:
    """Validate every local JSON Pointer once, including unreachable definitions."""

    def __init__(self, doc):
        self.doc = doc
        self.seen = set()
        self.active = set()
        self.visit(doc, "#", 0)

    def target(self, ref):
        require(isinstance(ref, str) and len(ref) <= 1024, "invalid_reference")
        require(ref == "#" or ref.startswith("#/"), "external_reference")
        value = self.doc
        for token in unquote(ref).split("/")[1:]:
            token = token.replace("~1", "/").replace("~0", "~")
            if isinstance(value, dict) and token in value:
                value = value[token]
            elif isinstance(value, list) and token.isdigit() and len(token) < 8 and int(token) < len(value):
                value = value[int(token)]
            else:
                raise Invalid("missing_reference", ref)
        return value

    def visit(self, value, path, hops):
        if not isinstance(value, (dict, list)):
            return
        if id(value) in self.active:
            raise Invalid("circular_reference", path)
        if id(value) in self.seen:
            return
        require(hops <= MAX_DEPTH, "reference_depth")
        self.active.add(id(value))
        if isinstance(value, dict) and "$ref" in value:
            ref = value["$ref"]
            target = self.target(ref)
            if id(target) in self.active:
                raise Invalid("circular_reference", path + "/$ref")
            self.visit(target, ref, hops + 1)
        entries = value.items() if isinstance(value, dict) else enumerate(value)
        for key, child in entries:
            part = str(key).replace("~", "~0").replace("/", "~1")
            self.visit(child, path + "/" + part, hops)
        self.active.remove(id(value))
        self.seen.add(id(value))

    def resolve(self, value):
        for _ in range(MAX_DEPTH):
            if "$ref" not in obj(value):
                return value
            value = self.target(value["$ref"])
        raise Invalid("reference_depth")


def safe_path(path):
    require(isinstance(path, str) and 0 < len(path) <= 512 and path.startswith("/")
            and not path.startswith("//"), "invalid_path")
    decoded = unquote(path)
    require(not re.search(r"[\x00-\x20\\?#%]", decoded)
            and not any(p in (".", "..") for p in decoded.split("/"))
            and not CREDENTIAL.search(decoded), "unsafe_path")
    # A concrete credential after an authentication path component must never
    # become a catalog entry. A named template parameter remains usable.
    segments = path.split("/")
    for left, right in zip(segments, segments[1:]):
        if SENSITIVE.fullmatch(unquote(left)) and right and not re.fullmatch(r"\{[\w.-]+\}", right):
            raise Invalid("unsafe_path")
    return path


def base_url(value):
    """Validate literal destinations without DNS. Execution rechecks DNS separately."""
    require(isinstance(value, str) and len(value) <= 512 and not CREDENTIAL.search(value)
            and not re.search(r"[\x00-\x20\\?#@{}]", value),
            "invalid_base_url")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        require(parsed.scheme in ("https", "http") and host and len(host) <= 253
                and parsed.port != 0 and not parsed.netloc.endswith(":"), "invalid_base_url")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            labels = host.split(".")
            require(len(labels) > 1 and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", l)
                    for l in labels) and re.fullmatch(r"[a-z][a-z0-9-]*", labels[-1])
                    and not host.endswith((".localhost", ".local", ".internal"))
                    and not all(re.fullmatch(r"(?:0x[0-9a-f]+|\d+)", l) for l in labels),
                    "unsafe_host")
        else:
            require(ip.is_global and not ip.is_multicast, "unsafe_host")
        safe_path(parsed.path or "/")
        return value.rstrip("/"), host
    except ValueError as exc:
        raise Invalid("invalid_base_url") from exc
