from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from unittest import TestCase


CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "gateway-contract"


class SchemaFailure(AssertionError):
    pass


def _resolve(root, reference):
    if not reference.startswith("#/"):
        raise SchemaFailure(f"External schema reference is not supported: {reference}")
    value = root
    for part in reference[2:].split("/"):
        value = value[part.replace("~1", "/").replace("~0", "~")]
    return value


def _type_matches(value, expected):
    return {
        "object": lambda: isinstance(value, dict),
        "array": lambda: isinstance(value, list),
        "string": lambda: isinstance(value, str),
        "integer": lambda: isinstance(value, int) and not isinstance(value, bool),
        "number": lambda: isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": lambda: isinstance(value, bool),
        "null": lambda: value is None,
    }[expected]()


def validate_schema(value, schema, root=None, path="$", *, quiet=False):
    root = root or schema
    try:
        if "$ref" in schema:
            return validate_schema(value, _resolve(root, schema["$ref"]), root, path)
        if "oneOf" in schema:
            matches = 0
            for candidate in schema["oneOf"]:
                try:
                    validate_schema(value, candidate, root, path)
                    matches += 1
                except SchemaFailure:
                    pass
            if matches != 1:
                raise SchemaFailure(f"{path}: expected exactly one schema match, got {matches}")
        for candidate in schema.get("allOf", []):
            validate_schema(value, candidate, root, path)
        if "not" in schema:
            try:
                validate_schema(value, schema["not"], root, path)
            except SchemaFailure:
                pass
            else:
                raise SchemaFailure(f"{path}: matched forbidden schema")
        if "const" in schema and value != schema["const"]:
            raise SchemaFailure(f"{path}: expected constant {schema['const']!r}")
        if "enum" in schema and value not in schema["enum"]:
            raise SchemaFailure(f"{path}: value is not in enum")
        expected = schema.get("type")
        if expected:
            expected = [expected] if isinstance(expected, str) else expected
            if not any(_type_matches(value, item) for item in expected):
                raise SchemaFailure(f"{path}: wrong type")
        if isinstance(value, dict):
            missing = set(schema.get("required", [])) - set(value)
            if missing:
                raise SchemaFailure(f"{path}: missing {sorted(missing)}")
            properties = schema.get("properties", {})
            for key, item in value.items():
                if key in properties:
                    validate_schema(item, properties[key], root, f"{path}.{key}")
                elif schema.get("additionalProperties") is False:
                    raise SchemaFailure(f"{path}: unexpected property {key}")
                elif isinstance(schema.get("additionalProperties"), dict):
                    validate_schema(item, schema["additionalProperties"], root, f"{path}.{key}")
            if len(value) > schema.get("maxProperties", len(value)):
                raise SchemaFailure(f"{path}: too many properties")
        if isinstance(value, list):
            if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
                raise SchemaFailure(f"{path}: invalid item count")
            if "items" in schema:
                for index, item in enumerate(value):
                    validate_schema(item, schema["items"], root, f"{path}[{index}]")
        if isinstance(value, str):
            if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", len(value)):
                raise SchemaFailure(f"{path}: invalid string length")
            if "pattern" in schema and not re.search(schema["pattern"], value):
                raise SchemaFailure(f"{path}: pattern mismatch")
            if schema.get("format") == "date":
                date.fromisoformat(value)
            elif schema.get("format") == "date-time":
                datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value < schema.get("minimum", value) or value > schema.get("maximum", value):
                raise SchemaFailure(f"{path}: number outside range")
    except (KeyError, ValueError, TypeError) as exc:
        if quiet:
            return False
        raise SchemaFailure(f"{path}: {exc}") from exc
    return True


class TestCanonicalContractExamples(TestCase):
    def _validate(self, example, schema):
        document = json.loads((CONTRACT / "examples" / example).read_text())
        definition = json.loads((CONTRACT / schema).read_text())
        self.assertTrue(validate_schema(document, definition))

    def test_sales_order_job_schema(self):
        self._validate("sales-order-job.json", "job-payload-v1.schema.json")

    def test_heartbeat_schema(self):
        self._validate("heartbeat.json", "heartbeat-v1.schema.json")

    def test_success_result_schema(self):
        self._validate("success-result.json", "result-payload-v1.schema.json")

    def test_retryable_result_schema(self):
        self._validate("retryable-error.json", "result-payload-v1.schema.json")

    def test_master_mismatch_result_schema(self):
        self._validate("master-mismatch-error.json", "result-payload-v1.schema.json")
