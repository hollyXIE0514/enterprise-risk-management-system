"""Fail-closed validator for the frozen v2 bundle schema's keyword subset.

This is a local Draft 2020-12 subset, not a general JSON Schema package.
Unknown schema keywords, formats or references raise instead of being ignored.
Cross-reference, provenance and business semantics remain separate gates.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path

from .gates import GateDecision, GateIssue


_KEYWORDS = frozenset({
    "$schema", "$id", "$defs", "$ref", "title", "description", "type",
    "properties", "required", "additionalProperties", "items",
    "allOf", "anyOf", "oneOf", "if", "then", "else", "enum", "const",
    "pattern", "format", "minLength", "minItems", "maxItems",
    "uniqueItems", "minProperties", "minimum",
})


def load_bundle_schema(root: Path | None = None) -> dict:
    path = (root or Path(__file__).resolve().parents[3] / "docs" / "d0") / (
        "agent-bundles.v2.schema.json")
    with path.open(encoding="utf-8") as source:
        schema = json.load(source)
    _assert_supported(schema)
    return schema


def _assert_supported(schema: Mapping) -> None:
    if not isinstance(schema, Mapping):
        raise ValueError("schema rule must be an object")
    extra = set(schema) - _KEYWORDS
    if extra:
        raise ValueError(f"unsupported schema keywords: {sorted(extra)}")
    if "format" in schema and schema["format"] not in ("date", "date-time"):
        raise ValueError("unsupported schema format")
    for name in ("$defs", "properties"):
        if name in schema:
            if not isinstance(schema[name], Mapping):
                raise ValueError(f"{name} must be an object")
            for child in schema[name].values():
                _assert_supported(child)
    for name in ("items", "additionalProperties", "if", "then", "else"):
        if isinstance(schema.get(name), Mapping):
            _assert_supported(schema[name])
        elif name in schema and name != "additionalProperties":
            raise ValueError(f"{name} needs a schema object")
    for name in ("allOf", "anyOf", "oneOf"):
        if name in schema:
            if not isinstance(schema[name], list) or not schema[name]:
                raise ValueError(f"{name} needs nonempty rule list")
            for child in schema[name]:
                _assert_supported(child)


def _kind(value: object, name: str) -> bool:
    try:
        finite_number = type(value) in (int, float) and math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        finite_number = False
    return {
        "null": lambda: value is None,
        "boolean": lambda: type(value) is bool,
        "integer": lambda: type(value) is int,
        "number": lambda: finite_number,
        "string": lambda: isinstance(value, str),
        "array": lambda: isinstance(value, list),
        "object": lambda: isinstance(value, Mapping),
    }.get(name, lambda: False)()


def _equal(left: object, right: object) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, Mapping):
        return (isinstance(right, Mapping) and set(left) == set(right) and
                all(_equal(left[key], right[key]) for key in left))
    if isinstance(left, list):
        return len(left) == len(right) and all(_equal(a, b) for a, b in zip(left, right))
    return left == right


def _format(value: str, name: str) -> bool:
    try:
        if name == "date":
            return date.fromisoformat(value).isoformat() == value
        if name == "date-time":
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.tzinfo is not None and parsed.utcoffset() is not None
    except ValueError:
        return False
    raise ValueError("unsupported schema format")


def _validate(value: object, schema: Mapping, root: Mapping,
              path: str, depth: int) -> list[GateIssue]:
    if depth > 80:
        raise ValueError("schema reference depth exceeded")
    issues: list[GateIssue] = []

    def fail(rule: str, at: str = path) -> None:
        issues.append(GateIssue("SCHEMA_" + rule, at))

    if "$ref" in schema:
        ref = schema["$ref"]
        if (not isinstance(ref, str) or not ref.startswith("#/$defs/") or
                ref.count("/") != 2 or
                ref[8:] not in root.get("$defs", {})):
            raise ValueError("unsupported or missing schema reference")
        issues.extend(_validate(value, root["$defs"][ref[8:]], root, path, depth + 1))
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not kinds or not all(isinstance(kind, str) for kind in kinds):
            raise ValueError("invalid schema type")
        if not any(_kind(value, kind) for kind in kinds):
            fail("TYPE")
            return issues
    if "const" in schema and not _equal(value, schema["const"]):
        fail("CONST")
    if "enum" in schema and not any(_equal(value, option) for option in schema["enum"]):
        fail("ENUM")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            fail("MIN_LENGTH")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            fail("PATTERN")
        if "format" in schema and not _format(value, schema["format"]):
            fail("FORMAT")
    if type(value) in (int, float) and "minimum" in schema:
        try:
            if not math.isfinite(value) or value < schema["minimum"]:
                fail("MINIMUM")
        except (OverflowError, TypeError):
            fail("MINIMUM")
    if isinstance(value, Mapping):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            fail("MIN_PROPERTIES")
        for name in schema.get("required", []):
            if name not in value:
                fail("REQUIRED", f"{path}.{name}")
        properties = schema.get("properties", {})
        for name, item in value.items():
            child_path = f"{path}.{name}"
            if name in properties:
                issues.extend(_validate(item, properties[name], root, child_path, depth + 1))
            elif schema.get("additionalProperties") is False:
                fail("ADDITIONAL_PROPERTY", child_path)
            elif isinstance(schema.get("additionalProperties"), Mapping):
                issues.extend(_validate(item, schema["additionalProperties"],
                                        root, child_path, depth + 1))
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            fail("MIN_ITEMS")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            fail("MAX_ITEMS")
        if schema.get("uniqueItems"):
            if any(_equal(value[i], value[j]) for i in range(len(value))
                   for j in range(i + 1, len(value))):
                fail("UNIQUE_ITEMS")
        if "items" in schema:
            for index, item in enumerate(value):
                issues.extend(_validate(item, schema["items"], root,
                                        f"{path}.{index}", depth + 1))
    for child in schema.get("allOf", []):
        issues.extend(_validate(value, child, root, path, depth + 1))
    for name in ("anyOf", "oneOf"):
        if name in schema:
            matches = sum(not _validate(value, child, root, path, depth + 1)
                          for child in schema[name])
            if (name == "anyOf" and matches == 0) or (name == "oneOf" and matches != 1):
                fail(name.upper())
    if "if" in schema:
        branch = "then" if not _validate(value, schema["if"], root, path, depth + 1) else "else"
        if branch in schema:
            issues.extend(_validate(value, schema[branch], root, path, depth + 1))
    return issues


def validate_schema(value: object, root: Mapping, *,
                    subschema: Mapping | None = None) -> GateDecision:
    """Apply exactly the supported keywords; unknown rules fail closed."""
    _assert_supported(root)
    rule = subschema if subschema is not None else root
    _assert_supported(rule)
    return GateDecision(tuple(_validate(value, rule, root, "$", 0)))
