from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import APIStatusError, APITimeoutError, OpenAI
from openai.types.responses import ParsedResponse
from pydantic import BaseModel


def _normalize_schema_for_openai(schema: Any) -> Any:
    """Normalize a JSON Schema for OpenAI Structured Outputs strict mode.

    OpenAI requires `additionalProperties: false` for object schemas.
    OpenAI also requires `required` to include every key in `properties`.
    We apply it recursively to avoid repeating doc lookups and to keep our Pydantic models simple.
    """

    if isinstance(schema, list):
        return [_normalize_schema_for_openai(v) for v in schema]
    if not isinstance(schema, dict):
        return schema

    out: dict[str, Any] = {}
    for k, v in schema.items():
        out[k] = _normalize_schema_for_openai(v)

    schema_type = out.get("type")
    is_object = schema_type == "object" or (isinstance(schema_type, list) and "object" in schema_type)
    if is_object or "properties" in out:
        out.setdefault("additionalProperties", False)
        props = out.get("properties")
        if isinstance(props, dict) and props:
            keys = list(props.keys())
            required = out.get("required")
            if not isinstance(required, list):
                out["required"] = keys
            else:
                missing = [k for k in keys if k not in required]
                if missing:
                    out["required"] = [*required, *missing]
    return out


class LlmClient(Protocol):
    def parse_model_from_input(
        self,
        *,
        input: Any,
        model: type[BaseModel],
        operation: str | None = None,
        timeout_s: float | None = None,
    ) -> BaseModel:
        """Return a Pydantic model parsed via OpenAI Structured Outputs."""

    def generate_json(
        self,
        *,
        prompt: str,
        json_schema: Mapping[str, Any],
        max_output_tokens: int | None = None,
        timeout_s: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return a JSON object that conforms to json_schema."""

    def generate_json_from_input(
        self,
        *,
        input: Any,
        json_schema: Mapping[str, Any],
        max_output_tokens: int | None = None,
        timeout_s: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return a JSON object that conforms to json_schema from a multimodal Responses API input."""


@dataclass(frozen=True)
class OpenAIResponsesClient:
    """Minimal OpenAI Responses API client via httpx (no extra deps).

    This is not used by tests; it's a runtime integration.
    """

    api_key: str
    model: str
    base_url: str = "https://api.openai.com/v1"
    timeout_s: float = 300.0
    _usage_events: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False, compare=False)

    @staticmethod
    def from_env(
        environ: Mapping[str, str] | None = None, *, model_override: str | None = None
    ) -> "OpenAIResponsesClient":
        env = os.environ if environ is None else environ
        api_key = (env.get("OPENAI_API_KEY") or "").strip()
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required")
        model = (model_override or "").strip() or (env.get("OPENAI_MODEL") or "").strip() or "gpt-4.1-mini"
        base_url = (env.get("OPENAI_BASE_URL") or "").strip() or "https://api.openai.com/v1"
        timeout_s = 300.0
        raw_timeout = (env.get("OPENAI_TIMEOUT_S") or "").strip()
        if raw_timeout:
            try:
                timeout_s = float(raw_timeout)
            except ValueError:
                pass
        return OpenAIResponsesClient(api_key=api_key, model=model, base_url=base_url.rstrip("/"), timeout_s=timeout_s)

    def _client(self, *, timeout_s: float | None) -> OpenAI:
        effective_timeout = self.timeout_s if timeout_s is None else float(timeout_s)
        return OpenAI(api_key=self.api_key, base_url=self.base_url, timeout=effective_timeout)

    def parse_model_from_input(
        self,
        *,
        input: Any,
        model: type[BaseModel],
        operation: str | None = None,
        timeout_s: float | None = None,
    ) -> BaseModel:
        """Parse a Pydantic model using Responses API Structured Outputs."""

        client = self._client(timeout_s=timeout_s)
        try:
            parsed: ParsedResponse[Any] = client.responses.parse(
                model=self.model,
                input=input,
                text_format=model,  # SDK converts Pydantic -> JSON Schema
                store=False,
            )
        except APITimeoutError as e:
            effective_timeout = self.timeout_s if timeout_s is None else float(timeout_s)
            raise TimeoutError(f"OpenAI request timed out (timeout={effective_timeout}s)") from e
        except APIStatusError as e:
            request_id = e.response.headers.get("x-request-id") or e.response.headers.get("request-id") or ""
            body_preview = (e.response.text or "")[:2000]
            rid = f" request_id={request_id}" if request_id else ""
            raise ValueError(f"OpenAI Responses API error {e.status_code}{rid}: {body_preview}") from e

        usage = getattr(parsed, "usage", None)
        if usage is not None:
            try:
                self._usage_events.append(
                    {
                        "provider": "openai",
                        "api": "responses.parse",
                        "operation": (operation or "").strip() or None,
                        "model": self.model,
                        "usage": usage.model_dump(),
                    }
                )
            except Exception:
                pass

        if parsed.output_parsed is None:
            # Fallback: try output_text as JSON (shouldn't happen for parse()).
            if not parsed.output_text:
                raise ValueError("LLM response did not include parsed output")
            try:
                obj = json.loads(parsed.output_text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"LLM returned non-JSON output_text: {parsed.output_text[:200]!r}") from exc
            return model.model_validate(obj)

        if isinstance(parsed.output_parsed, BaseModel):
            return parsed.output_parsed
        return model.model_validate(parsed.output_parsed)

    def take_usage_events(self) -> list[dict[str, Any]]:
        out = list(self._usage_events)
        self._usage_events.clear()
        return out

    def generate_json(
        self,
        *,
        prompt: str,
        json_schema: Mapping[str, Any],
        max_output_tokens: int | None = None,
        timeout_s: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.generate_json_from_input(
            input=prompt,
            json_schema=json_schema,
            max_output_tokens=max_output_tokens,
            timeout_s=timeout_s,
            metadata=metadata,
        )

    def generate_json_from_input(
        self,
        *,
        input: Any,
        json_schema: Mapping[str, Any],
        operation: str | None = None,
        max_output_tokens: int | None = None,
        timeout_s: float | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_schema = _normalize_schema_for_openai(dict(json_schema))
        client = self._client(timeout_s=timeout_s)

        kwargs: dict[str, Any] = {
            "model": self.model,
            "store": False,
            "input": input,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "output",
                    "schema": normalized_schema,
                    "strict": True,
                }
            },
        }
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = int(max_output_tokens)
        if metadata:
            kwargs["metadata"] = dict(metadata)

        try:
            resp = client.responses.create(**kwargs)
        except APITimeoutError as e:
            effective_timeout = self.timeout_s if timeout_s is None else float(timeout_s)
            raise TimeoutError(f"OpenAI request timed out (timeout={effective_timeout}s)") from e
        except APIStatusError as e:
            request_id = e.response.headers.get("x-request-id") or e.response.headers.get("request-id") or ""
            body_preview = (e.response.text or "")[:2000]
            rid = f" request_id={request_id}" if request_id else ""
            raise ValueError(f"OpenAI Responses API error {e.status_code}{rid}: {body_preview}") from e

        usage = getattr(resp, "usage", None)
        if usage is not None:
            try:
                self._usage_events.append(
                    {
                        "provider": "openai",
                        "api": "responses.create",
                        "operation": (operation or "").strip() or None,
                        "model": self.model,
                        "usage": usage.model_dump(),
                    }
                )
            except Exception:
                pass

        output_text: str | None = None
        for item in resp.output or []:
            for content in item.content or []:
                if getattr(content, "type", None) == "output_text":
                    output_text = getattr(content, "text", None)
        if not output_text:
            raise ValueError("LLM response did not include output_text")

        try:
            obj = json.loads(output_text)
        except json.JSONDecodeError as e:
            raise ValueError(f"LLM returned non-JSON output_text: {output_text[:200]!r}") from e
        if not isinstance(obj, dict):
            raise ValueError("LLM JSON output must be an object")
        return obj
