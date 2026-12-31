"""Match the active scoped endpoint and verify the bounded import projection."""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select

from app.broker import evidence
from app.failures.fingerprint import digest, safe_field
from app.models.application import ApiSpecImport
from app.models.registry import Api, ApiEndpoint, ApiVersion


@dataclass(frozen=True, repr=False)
class ExecutionData:
    """Request-local wire values. Never attach these to ORM rows, logs or prompts."""
    headers: dict
    query_params: dict
    body: dict | None

    def changed(self, action, changes):
        body = dict(self.body) if self.body is not None else None
        query = dict(self.query_params)
        for change in changes:
            if action == "retry_after":
                continue
            container = query if change.get("location", "body") == "query" else body
            key = change["field"]
            if container is None or key not in container:
                raise ValueError("Missing correction source")
            value = container.pop(key)
            if action == "normalize_field_type":
                if container is not body:
                    raise ValueError("Expected a body field")
                container[key] = _canonical_integer(value)
            elif action == "parameter_rename":
                target = change["rename_to"]
                if target in container or target == key:
                    raise ValueError("Conflicting correction target")
                container[target] = value
            elif action != "remove_optional_field":
                raise ValueError("Unknown correction")
        return ExecutionData(self.headers, query, body)


def _canonical_integer(value):
    # Do not round, strip padding, parse exponents or lose precision in JSON clients.
    if type(value) is not str or not re.fullmatch(r"0|-?[1-9][0-9]{0,15}", value):
        raise ValueError("Not a canonical decimal integer")
    number = int(value)
    if abs(number) > 2**53 - 1:
        raise ValueError("Outside the interoperable JSON integer range")
    return number


def _kind(value):
    return {str:"string", int:"integer", float:"number", dict:"object",
            list:"array", bool:"boolean", type(None):"null"}.get(type(value))


def _alias(name):
    return name.replace("_", "").replace("-", "").casefold()


@dataclass
class Contract:
    snapshot: dict = field(default_factory=dict)
    definitions: dict = field(default_factory=dict)
    version: str | None = None
    ambiguous: bool = False
    idempotent: bool = False

    def resolve(self, shape):
        for _ in range(20):
            if not isinstance(shape, dict) or "$ref" not in shape:
                return shape
            ref = shape["$ref"]
            if not ref.startswith("#/components/schemas/"):
                return False
            key = ref[len('#/components/schemas/'):].replace("~1", "/").replace("~0", "~")
            shape = self.definitions.get(key, False)
        return False

    def valid(self, value, shape, *, response=False):
        """Response checks return None when validation cannot be completed."""
        budget = 10000

        def check(v, spec, depth=0):
            nonlocal budget
            budget -= 1
            if depth > 20 or budget < 0:
                raise ValueError("Schema budget exceeded")
            spec = evidence.resolve_response(spec, self.definitions) if response else self.resolve(spec)
            if isinstance(spec, bool):
                return spec
            if v is None and spec.get("nullable"):
                if response and spec.keys() & {"enum_hashes", "not", "oneOf", "allOf", "anyOf"}:
                    raise evidence.InsufficientEvidence
                return True
            if response and not evidence.constraints(v, spec):
                return False
            if not response and "pattern" in spec and isinstance(v, str) and not evidence.matches(v, spec["pattern"]):
                return False
            kinds = spec.get("type", [])
            if isinstance(kinds, str):
                kinds = [kinds]
            if kinds and _kind(v) not in kinds and not (type(v) is int and "number" in kinds):
                return False
            if "enum_hashes" in spec and digest(v) not in spec["enum_hashes"]:
                return False
            if "oneOf" in spec and sum(check(v, s, depth+1) for s in spec["oneOf"]) != 1:
                return False
            if "anyOf" in spec:
                matches = (check(v, s, depth+1) for s in spec["anyOf"])
                # Check every response alternative so unsupported evidence cannot hide
                # behind a successful first branch. Preserve lazy request validation.
                if not any(list(matches) if response else matches):
                    return False
            if not all(check(v, s, depth+1) for s in spec.get("allOf", [])):
                return False
            if "not" in spec and check(v, spec["not"], depth+1):
                return False
            if isinstance(v, dict):
                if not set(spec.get("required", [])).issubset(v):
                    return False
                for trigger, names in spec.get("dependentRequired", {}).items():
                    if trigger in v and not set(names).issubset(v):
                        return False
                props = spec.get("properties", {})
                return all(check(item, props.get(k, spec.get("additionalProperties", True)), depth+1)
                           for k, item in v.items())
            if isinstance(v, list):
                if not spec.get("minItems", 0) <= len(v) <= spec.get("maxItems", len(v)):
                    return False
                prefix = spec.get("prefixItems", [])
                return all(check(item, prefix[i] if i < len(prefix) else spec.get("items", True), depth+1)
                           for i, item in enumerate(v))
            if isinstance(v, str):
                return spec.get("minLength", 0) <= len(v) <= spec.get("maxLength", len(v))
            if type(v) in (int, float):
                return spec.get("minimum", v) <= v <= spec.get("maximum", v)
            return True

        try:
            return check(value, shape)
        except (TypeError, ValueError, RecursionError, AttributeError, OverflowError):
            return None if response else False

    def body_schema(self):
        request = self.snapshot.get("request", {})
        return self.resolve(request.get("application/json", {}) if "responses" in self.snapshot else request)

    def fields(self, location):
        if location == "query":
            params = [p for p in self.snapshot.get("parameters", []) if p["location"] == "query"]
            return {p["name"]:p.get("schema", {}) for p in params}, {p["name"] for p in params if p["is_required"]}
        spec = self.body_schema()
        if not isinstance(spec, dict):
            return {}, set()
        return spec.get("properties", {}), set(spec.get("required", []))

    def request_valid(self, data):
        if self.ambiguous:
            return False
        if data.body is None:
            if self.snapshot.get("body_required"):
                return False
        elif not self.valid(data.body, self.body_schema()):
            return False
        props, required = self.fields("query")
        return required.issubset(data.query_params) and all(
            self.valid(data.query_params[k], shape) for k, shape in props.items() if k in data.query_params)

    def integer_edits(self, data):
        """Only repair unambiguous top-level JSON integer fields. Never store values."""
        if self.ambiguous or not self.version or not data.body or self.request_valid(data):
            return []
        props, _ = self.fields("body")
        edits = []
        for key, value in data.body.items():
            spec = self.resolve(props.get(key))
            if not (isinstance(spec, dict) and spec.get("type") == "integer" and type(value) is str):
                continue
            if not safe_field(key) or spec.get("format") not in (None, "int32", "int64"):
                return []
            try:
                n = _canonical_integer(value)
            except ValueError:
                return []
            if spec.get("format") == "int32" and not -2**31 <= n < 2**31:
                return []
            edits.append({"location": "body", "field": key})
            if len(edits) > 8:
                return []
        if edits and self.request_valid(data.changed("normalize_field_type", edits)):
            return sorted(edits, key=lambda item: item["field"])
        return []

    def allows(self, action, changes, data):
        if action == "contract_transform":
            from .transforms import proposal
            return bool(changes) and changes == proposal(self, data)[0]
        if action == "normalize_field_type":
            return bool(changes) and changes == self.integer_edits(data)
        if self.ambiguous:
            return False
        touched = set()
        for change in changes:
            if action == "retry_after":
                continue
            location = change.get("location", "body")
            source, target = change["field"], change.get("rename_to")
            props, required = self.fields(location)
            keys = {(location, source), (location, target)} if target else {(location, source)}
            if touched & keys or source in required:
                return False
            touched.update(keys)
            if action == "remove_optional_field":
                if source not in props or "responses" not in self.snapshot:
                    return False
            elif props:
                if target not in props or source in props:
                    return False
            elif _alias(source) != _alias(target) or source == target:
                # With no declared fields only a spelling convention change is eligible.
                return False
        try:
            return self.request_valid(data.changed(action, changes))
        except ValueError:
            return False

    def query_alias(self, data):
        """Generic validation errors need a unique, required, missing query key."""
        from .transforms import BLOCK
        if not self.version or self.request_valid(data):
            return []
        edits = self.rename(data)
        if not edits or edits[0]["location"] != "query":
            return []
        source, target = edits[0]["field"], edits[0]["rename_to"]
        props, required = self.fields("query")
        if (set(data.query_params) - props.keys() != {source} or required - data.query_params.keys() != {target}
                or BLOCK.search(source) or BLOCK.search(target)
                or not isinstance(props[target], dict) or props[target].get("type") != "string"
                or props[target].keys() - {"type","minLength","maxLength","enum_hashes"}
                or source.replace("-", "_") != target.replace("-", "_")):
            return []
        return edits

    def rename(self, data):
        matches = []
        for loc, values in (("body", data.body or {}), ("query", data.query_params)):
            props, required = self.fields(loc)
            for key in values:
                if key in props or not safe_field(key):
                    continue
                targets = [k for k in props if safe_field(k) and _alias(k) == _alias(key)]
                if len(targets) == 1 and targets[0] in required and targets[0] not in values:
                    matches.append(dict(field=key, rename_to=targets[0], location=loc))
        return matches if len(matches) == 1 and self.allows("parameter_rename", matches, data) else []

    def prompt(self):
        if not self.snapshot:
            return None
        # Structural names and types only. Omit examples, values and credentials.
        result = {}
        for loc in ("body", "query"):
            props, required = self.fields(loc)
            result[loc] = {k: {"type": v.get("type"), "required": k in required}
                           for k, v in list(props.items())[:128] if safe_field(k) and isinstance(v, dict)}
        return result

    def rule(self):
        from app.config import get_settings
        return get_settings().verification_rules.get(self.version) if self.version else None

    @staticmethod
    def business_state(body):
        if not isinstance(body, dict):
            return None
        states = {str(body.get(k, "")).strip().lower() for k in ("status", "transaction_status", "state")}
        if (any(body.get(k) is False for k in ("success", "ok", "saved", "processed"))
                or states & {"failed", "failure", "error", "rejected", "cancelled", "canceled", "declined", "denied"}
                or body.get("error") or body.get("errors")):
            return "business_failure"
        if states & {"pending", "accepted", "queued", "processing", "in_progress"}:
            return "pending"

    def _receipt(self, value, shape):
        """A required key with no meaningful value constraint is not evidence."""
        spec = self.resolve(shape)
        if not isinstance(spec, dict) or value is None or value is False:
            return False
        if isinstance(value, str) and not value.strip():
            return False
        if spec.get("enum_hashes"):
            return True
        if isinstance(value, dict):
            return bool(spec.get("required")) and all(
                self._receipt(value[k], spec.get("properties", {}).get(k)) for k in spec["required"])
        if isinstance(value, list):
            return bool(value) and not spec.get("prefixItems") and all(
                self._receipt(v, spec.get("items")) for v in value)
        return bool(spec.get("type") or spec.get("format") or spec.get("pattern"))

    def outcome(self, response):
        status, body = response.status_code, response.body
        if not response.is_success or not 200 <= status < 300:
            return "http_failure"
        if status == 202:
            return "pending"
        rule = self.rule()
        if rule and rule.matches(body, failure=True):
            return "business_failure"
        state = self.business_state(body)
        if state:
            return state
        if self.ambiguous:
            return "ambiguous_endpoint"
        responses = self.snapshot.get("responses", {})
        media = responses.get(str(status), responses.get("2XX", responses.get("default")))
        if responses and media is None:
            return "unexpected_status"
        shape = (media or {}).get("application/json")
        if media and shape is None:
            return "unconfirmed"
        if shape is not None:
            checked = self.valid(body, shape, response=True)
            if checked is None:
                return "unconfirmed"
            if not checked:
                return "response_schema_mismatch"
        if rule:
            return "verified" if rule.matches(body) else "unconfirmed"
        # Do not let a generic success flag bypass an under-specified required receipt.
        spec = self.resolve(shape) if shape else {}
        if isinstance(spec, dict):
            if spec.get("enum_hashes") and body is not None:
                return "verified"
            if isinstance(body, dict) and spec.get("required"):
                props = spec.get("properties", {})
                if not all(self._receipt(body[k], props.get(k)) for k in spec["required"]):
                    return "unconfirmed"
                return "verified"
            if isinstance(body, list) and body and not spec.get("prefixItems") and spec.get("type") == "array":
                if all(self._receipt(item, spec.get("items")) for item in body):
                    return "verified"
        if isinstance(body, dict) and any(body.get(k) is True for k in ("saved", "success", "ok", "processed")):
            return "verified"
        return "unconfirmed"


async def contract_for(db, scope, request):
    path = urlsplit(request.endpoint_path).path
    query = (select(ApiEndpoint.path, ApiVersion.id).select_from(ApiEndpoint)
             .join(Api, Api.id == ApiEndpoint.api_id)
             .join(ApiVersion, ApiVersion.endpoint_id == ApiEndpoint.id)
             .where(Api.application_id == scope["application_id"], Api.environment_id == scope["environment_id"],
                    Api.id == request.api_id, ApiEndpoint.method == request.method, ApiEndpoint.is_active,
                    ApiVersion.is_current, ApiVersion.deprecated_at.is_(None),
                    (ApiEndpoint.path == path) | ApiEndpoint.path.contains("{")))
    # Only load a schema snapshot for the selected endpoint.
    rows = (await db.execute(query)).all()
    exact = [v for template, v in rows if template == path]
    versions = exact or [v for template, v in rows if len(template.split("/")) == len(path.split("/"))
                         and all(a == b or (b and re.fullmatch(r"\{[^{}]+\}", a))
                                 for a,b in zip(template.split("/"), path.split("/")))]
    if len(versions) != 1:
        return Contract(ambiguous=bool(versions))
    version = await db.get(ApiVersion, versions[0])
    if not version or not version.is_current or version.deprecated_at is not None:
        return Contract(ambiguous=True)
    snapshot = version.schema_snapshot or {}
    definitions = {}
    if "$ref" in str(snapshot):
        imports = select(ApiSpecImport.raw_spec).filter_by(**scope, status="COMPLETED")
        if snapshot.get("import_id"):
            imports = imports.where(ApiSpecImport.id == UUID(snapshot["import_id"]))
        else:
            # Legacy snapshots predate the direct import link. Match exact catalog ownership.
            imports = imports.where(ApiSpecImport.raw_spec["summary"].as_string().contains(str(request.api_id)))
        for record in await db.scalars(imports.limit(2)):
            if any(a.get("api_id") == str(request.api_id) for a in record["summary"]["apis"]):
                definitions = record["catalog"]["schemas"]
                break
    idempotent = await db.scalar(select(ApiEndpoint.is_idempotent).filter_by(id=version.endpoint_id))
    return Contract(snapshot, definitions, str(version.id), idempotent=bool(idempotent))
