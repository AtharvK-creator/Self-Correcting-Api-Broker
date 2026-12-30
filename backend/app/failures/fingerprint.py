"""Frozen v1 identity. Changing normalization requires a new version."""
import hashlib
import json
import re
from urllib.parse import urlsplit

_SECRET = re.compile(r"password|passwd|secret|token|api[-_]?key|auth|credential|cookie|signature|session|private[-_]?key", re.I)
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}")
_ID = re.compile(r"\d+|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|[0-9a-f]{24,}|\{[^/]+\}", re.I)


def safe_field(name):
    return isinstance(name, str) and _FIELD.fullmatch(name) and not _SECRET.search(name)


def normalized_path(url):
    path = urlsplit(url).path
    parts = []
    redact_next = False
    for segment in path.split("/"):
        if not segment:
            parts.append("")
        elif redact_next:
            parts.append("{redacted}")
        elif _ID.fullmatch(segment):
            parts.append("{id}")
        elif not _FIELD.fullmatch(segment) or len(segment) > 40:
            parts.append("{redacted}")
        else:
            parts.append(segment)
        redact_next = bool(re.fullmatch(r"tokens?|secrets?|password|api[-_]?key|credentials?|reset-password", segment, re.I))
    return "/".join(parts) or "/"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def shape(value):
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items() if safe_field(k)}
    if isinstance(value, list):
        # Ignore order, cardinality and duplicate shapes, retain heterogeneous types.
        return sorted({canonical(shape(item)) for item in value})
    return type(value).__name__


def identity(request, failure, scope):
    path = normalized_path(request.endpoint_path)
    body = failure.error_detail.get("body")
    keys = sorted(k for k in body if safe_field(k)) if isinstance(body, dict) else []
    structure = {"query": shape(request.query_params), "body": shape(request.body)}
    fp = digest([str(scope["application_id"]), str(scope["environment_id"]),
                 str(request.api_id), path, request.method.upper(), failure.failure_class,
                 failure.http_status, keys, structure])
    return "fp_v1_" + fp, path, keys, digest(structure)
