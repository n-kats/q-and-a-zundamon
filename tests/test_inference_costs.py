from __future__ import annotations

import json
from pathlib import Path

from app.qa.inference_costs import compute_cost_usd, load_inference_costs_config


def test_load_inference_costs_config_ok(tmp_path: Path) -> None:
    p = tmp_path / "costs.json"
    p.write_text(
        json.dumps(
            {
                "usd_jpy": {"rate": 150.0, "date": "2026-01-01", "source": "x"},
                "models": {"gpt-5-mini": {"input_per_1m_usd": 1.0, "output_per_1m_usd": 2.0}},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_inference_costs_config(p)
    assert cfg.fx.usd_jpy == 150.0
    assert "gpt-5-mini" in cfg.models


def test_compute_cost_usd_uses_cached_tokens_and_prefix_match() -> None:
    cfg = load_inference_costs_config(Path("configs/inference_costs.json"))
    # Override to a known simple config inline by emulating config fields is not worth it;
    # instead test prefix matching and presence of result.
    usage = {
        "input_tokens": 1000,
        "input_tokens_details": {"cached_tokens": 200},
        "output_tokens": 500,
        "total_tokens": 1500,
    }
    cost_usd, breakdown = compute_cost_usd(model="gpt-5-mini-2026-01-05", usage=usage, config=cfg)
    assert cost_usd is not None
    assert breakdown["model_pricing_key"].startswith("gpt-5-mini")
    assert abs(cost_usd - 0.001205) < 1e-9
