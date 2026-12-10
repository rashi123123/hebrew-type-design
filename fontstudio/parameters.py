"""Bounded affine relationships between authored landmarks in font units."""

import math
import re

from .checks import require

IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9.]{0,62}")


def finite(value, lo=-8192, hi=8192):
    require(
        type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi,
        "INVALID_COORDINATE",
    )
    return value


def coordinate(value, lookup):
    if isinstance(value, str):
        require(value.startswith("$"), "UNKNOWN_TOKEN")
        return lookup(value[1:])
    if isinstance(value, dict):
        require(value.keys() == {"offset", "terms"}, "INVALID_EXPRESSION")
        terms = value["terms"]
        require(isinstance(terms, dict) and 1 <= len(terms) <= 32, "INVALID_EXPRESSION")
        result = finite(value["offset"])
        for name, factor in sorted(terms.items()):
            result += lookup(name) * finite(factor, -32, 32)
        return finite(result)
    return finite(value)


def token_values(tokens, overrides=None):
    """Resolve a drawing or local glyph correction without changing its source records."""
    require(isinstance(tokens, dict) and len(tokens) <= 256, "INVALID_TOKENS")
    overrides = {} if overrides is None else overrides
    require(isinstance(overrides, dict) and overrides.keys() <= tokens.keys(), "UNKNOWN_TOKEN")
    values, active = {}, set()

    def get(name):
        require(isinstance(name, str) and name in tokens, "UNKNOWN_TOKEN")
        if name in values:
            return values[name]
        require(name not in active and len(active) < 32, "CYCLIC_OR_DEEP_TOKEN")
        spec = tokens[name]
        fields = {"min", "max", "unit", "source", "overridable"}
        require(isinstance(spec, dict) and spec.keys() in (fields | {"value"}, fields | {"derive"}), "INVALID_TOKEN")
        require(IDENT.fullmatch(name) and spec["unit"] == "fu" and type(spec["overridable"]) is bool, "INVALID_TOKEN")
        require(isinstance(spec["source"], str) and 0 < len(spec["source"].strip()) <= 600, "INVALID_TOKEN")
        lo, hi = finite(spec["min"]), finite(spec["max"])
        active.add(name)
        result = coordinate(spec["derive"], get) if "derive" in spec else finite(spec["value"])
        if name in overrides:
            require(spec["overridable"], "TOKEN_LOCKED")
            result = overrides[name]
        values[name] = finite(result, lo, hi)
        active.remove(name)
        return values[name]

    for name in tokens:
        get(name)
    return values


def resolve_coordinate(value, values):
    def get(name):
        require(name in values, "UNKNOWN_TOKEN")
        return values[name]

    return coordinate(value, get)
