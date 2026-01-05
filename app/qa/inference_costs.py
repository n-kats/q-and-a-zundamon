from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ModelPrice:
    input_per_1m_usd: float
    output_per_1m_usd: float
    cached_input_per_1m_usd: float | None = None


@dataclass(frozen=True)
class FxRate:
    usd_jpy: float
    date: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class InferenceCostsConfig:
    models: dict[str, ModelPrice]
    fx: FxRate


def load_inference_costs_config(path: str | Path) -> InferenceCostsConfig:
    p = Path(path)
    obj = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("inference costs config must be a JSON object")

    fx_obj = obj.get("usd_jpy")
    if not isinstance(fx_obj, dict):
        raise ValueError("inference costs config must include usd_jpy object")
    rate = fx_obj.get("rate")
    if not isinstance(rate, (int, float)):
        raise ValueError("usd_jpy.rate must be a number")
    fx = FxRate(
        usd_jpy=float(rate),
        date=(fx_obj.get("date") if isinstance(fx_obj.get("date"), str) else None),
        source=(fx_obj.get("source") if isinstance(fx_obj.get("source"), str) else None),
    )

    models_obj = obj.get("models")
    if not isinstance(models_obj, dict):
        raise ValueError("inference costs config must include models object")
    models: dict[str, ModelPrice] = {}
    for model, price_obj in models_obj.items():
        if not isinstance(model, str) or not model.strip():
            continue
        if not isinstance(price_obj, dict):
            continue
        inp = price_obj.get("input_per_1m_usd")
        out = price_obj.get("output_per_1m_usd")
        cached = price_obj.get("cached_input_per_1m_usd")
        if not isinstance(inp, (int, float)) or not isinstance(out, (int, float)):
            continue
        cached_val = float(cached) if isinstance(cached, (int, float)) else None
        models[model] = ModelPrice(
            input_per_1m_usd=float(inp),
            output_per_1m_usd=float(out),
            cached_input_per_1m_usd=cached_val,
        )
    if not models:
        raise ValueError("inference costs config must include at least one model pricing entry")
    return InferenceCostsConfig(models=models, fx=fx)


def _num(obj: Any) -> float | None:
    if isinstance(obj, (int, float)):
        return float(obj)
    return None


def compute_cost_usd(
    *,
    model: str,
    usage: dict[str, Any],
    config: InferenceCostsConfig,
) -> tuple[float | None, dict[str, Any]]:
    """
    Returns (cost_usd, breakdown).

    If model pricing is missing, returns (None, {"error": ...}).
    """

    model_norm = (model or "").strip()
    price = config.models.get(model_norm)
    matched_key = model_norm
    if price is None and model_norm:
        # Accept model snapshot ids like "gpt-5-mini-2025-09-12" by prefix matching the longest known key.
        best_key = ""
        for key in config.models.keys():
            if not key:
                continue
            if model_norm == key:
                best_key = key
                break
            if model_norm.startswith(key) and len(key) > len(best_key):
                best_key = key
        if best_key:
            price = config.models.get(best_key)
            matched_key = best_key
    if price is None:
        return None, {"error": f"pricing for model not found: {model_norm}"}

    input_tokens = int(_num(usage.get("input_tokens")) or 0)
    output_tokens = int(_num(usage.get("output_tokens")) or 0)
    total_tokens = int(_num(usage.get("total_tokens")) or (input_tokens + output_tokens))

    cached_tokens = 0
    itd = usage.get("input_tokens_details")
    if isinstance(itd, dict):
        cached_tokens = int(_num(itd.get("cached_tokens")) or 0)
    non_cached_input = max(0, input_tokens - cached_tokens)

    cached_rate = price.cached_input_per_1m_usd
    if cached_rate is None:
        cached_rate = price.input_per_1m_usd

    input_cost = (non_cached_input / 1_000_000.0) * price.input_per_1m_usd
    cached_input_cost = (cached_tokens / 1_000_000.0) * cached_rate
    output_cost = (output_tokens / 1_000_000.0) * price.output_per_1m_usd

    cost = input_cost + cached_input_cost + output_cost
    breakdown = {
        "model_pricing_key": matched_key,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cached_input_tokens": cached_tokens,
        "non_cached_input_tokens": non_cached_input,
        "rates_usd_per_1m": {
            "input": price.input_per_1m_usd,
            "cached_input": cached_rate,
            "output": price.output_per_1m_usd,
        },
        "cost_usd_parts": {
            "input": input_cost,
            "cached_input": cached_input_cost,
            "output": output_cost,
        },
    }
    return cost, breakdown


def usd_to_jpy(*, usd: float, config: InferenceCostsConfig) -> float:
    return float(usd) * float(config.fx.usd_jpy)


def build_cost_report(
    *,
    events: list[dict[str, Any]],
    config: InferenceCostsConfig,
) -> dict[str, Any]:
    total_usd = 0.0
    total_jpy = 0.0
    per_event: list[dict[str, Any]] = []
    by_operation: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}

    for e in events:
        model = (e.get("model") or "").strip()
        operation = (e.get("operation") or "").strip() or "unknown"
        usage = e.get("usage") if isinstance(e.get("usage"), dict) else {}
        cost_usd, breakdown = compute_cost_usd(model=model, usage=usage, config=config)
        cost_jpy = usd_to_jpy(usd=cost_usd, config=config) if cost_usd is not None else None

        item = {
            "provider": e.get("provider"),
            "api": e.get("api"),
            "operation": operation,
            "model": model,
            "usage": usage,
            "cost_usd": cost_usd,
            "cost_jpy": cost_jpy,
            "breakdown": breakdown,
        }
        per_event.append(item)

        if cost_usd is not None:
            total_usd += float(cost_usd)
            total_jpy += float(cost_jpy or 0.0)

        op_bucket = by_operation.setdefault(operation, {"cost_usd": 0.0, "cost_jpy": 0.0, "events": 0})
        if cost_usd is not None:
            op_bucket["cost_usd"] += float(cost_usd)
            op_bucket["cost_jpy"] += float(cost_jpy or 0.0)
        op_bucket["events"] += 1

        model_bucket = by_model.setdefault(model or "unknown", {"cost_usd": 0.0, "cost_jpy": 0.0, "events": 0})
        if cost_usd is not None:
            model_bucket["cost_usd"] += float(cost_usd)
            model_bucket["cost_jpy"] += float(cost_jpy or 0.0)
        model_bucket["events"] += 1

    return {
        "fx": {
            "usd_jpy": config.fx.usd_jpy,
            "date": config.fx.date,
            "source": config.fx.source,
        },
        "total": {"cost_usd": total_usd, "cost_jpy": total_jpy, "events": len(events)},
        "by_operation": by_operation,
        "by_model": by_model,
        "events": per_event,
    }
