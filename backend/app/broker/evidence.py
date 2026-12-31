"""Bounded checks for a projected response. Never execute a supplier's regex."""
from datetime import date, datetime, time
import math
import re


class InsufficientEvidence(ValueError):
    """Unknown semantics must escape negation and composition."""


# One anchored ASCII class. No arbitrary regex, captures or user-supplied literals.
_PATTERN = re.compile(r"\^\[((?:A-Z|a-z|0-9|_){1,4})\](\+|\*|\?|\{[0-9]{1,5}(?:,[0-9]{1,5})?\})?\$")


def pattern_bounds(pattern):
    match = _PATTERN.fullmatch(pattern) if isinstance(pattern, str) and len(pattern) <= 64 else None
    if not match:
        return None
    alphabet, repeat = match.groups()
    if repeat and repeat.startswith("{"):
        parts = repeat[1:-1].split(",")
        lo, hi = int(parts[0]), int(parts[-1])
        if lo > hi:
            return None
    else:
        lo, hi = {None: (1, 1), "+": (1, None), "*": (0, None), "?": (0, 1)}[repeat]
    return alphabet, lo, hi


def matches(value, pattern):
    bounds = pattern_bounds(pattern)
    if bounds is None:
        raise InsufficientEvidence
    chars, lo, hi = bounds
    return (len(value) >= lo and (hi is None or len(value) <= hi)
            and all(("A-Z" in chars and "A" <= c <= "Z")
                    or ("a-z" in chars and "a" <= c <= "z")
                    or ("0-9" in chars and "0" <= c <= "9")
                    or ("_" in chars and c == "_") for c in value))


_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_TIME = r"[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
_FORMATS = {"date": (_DATE, date), "time": (_TIME, time), "date-time": (_DATE + "[Tt]" + _TIME, datetime)}


def format_valid(value, fmt):
    if fmt in ("int32", "int64"):
        limit = 2 ** (int(fmt[3:]) - 1)
        return type(value) is int and -limit <= value < limit
    if fmt not in _FORMATS and fmt != "uuid":
        raise InsufficientEvidence
    if not isinstance(value, str):
        return False
    if fmt == "uuid":
        return bool(re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", value))
    syntax, parser = _FORMATS[fmt]
    if not re.fullmatch(syntax, value):
        return False
    try:
        parser.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


_KEYWORDS = frozenset("""
type properties items additionalProperties not oneOf allOf anyOf prefixItems required
dependentRequired format pattern minimum maximum minLength maxLength minItems maxItems
enum_hashes nullable default_false singleton_allowed alias_hashes
""".split())


def resolve_response(shape, definitions):
    # Unlike request resolution, an unresolved pointer is not the false schema.
    for _ in range(20):
        if isinstance(shape, bool):
            return shape
        if not isinstance(shape, dict):
            raise InsufficientEvidence
        if "$ref" not in shape:
            if shape.keys() - _KEYWORDS:
                raise InsufficientEvidence
            return shape
        ref = shape["$ref"]
        prefix = "#/components/schemas/"
        if len(shape) != 1 or not isinstance(ref, str) or not ref.startswith(prefix):
            raise InsufficientEvidence
        key = ref[len(prefix):].replace("~1", "/").replace("~0", "~")
        shape = definitions.get(key)
    raise InsufficientEvidence


def constraints(value, spec):
    if type(value) is float and not math.isfinite(value):
        return False
    if "format" in spec and not format_valid(value, spec["format"]):
        return False
    if "pattern" in spec and (not isinstance(value, str) or not matches(value, spec["pattern"])):
        return False
    return True


def guidance(outcome):
    """Only broker-owned wording, never echo the receipt."""
    reasons = {
        "pending": "The upstream accepted the request. Completion is pending.",
        "response_schema_mismatch": "The response did not match the registered contract.",
        "unconfirmed": "The response did not provide enough verifiable evidence.",
        "unexpected_status": "The HTTP status was not declared for this operation.",
        "ambiguous_endpoint": "The operation could not be identified uniquely.",
    }
    if outcome in reasons:
        return reasons[outcome] + " The operation may have taken effect. Reconcile before retry."
    return None
