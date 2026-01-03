from __future__ import annotations

from app.integrations.llm_client import _normalize_schema_for_openai


def test_normalize_schema_adds_additional_properties_false_to_objects() -> None:
    raw = {
        "type": "object",
        "properties": {
            "a": {"type": "string"},
            "b": {"type": "object", "properties": {"c": {"type": "number"}}},
        },
        "required": ["a", "b"],
    }
    normalized = _normalize_schema_for_openai(raw)

    assert normalized["additionalProperties"] is False
    assert normalized["properties"]["b"]["additionalProperties"] is False


def test_normalize_schema_fills_required_with_all_property_keys() -> None:
    raw = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
        "required": ["a"],
    }
    normalized = _normalize_schema_for_openai(raw)
    assert normalized["required"] == ["a", "b"]
