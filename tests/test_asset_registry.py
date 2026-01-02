from __future__ import annotations

import json
from pathlib import Path

from app.core.assets_registry import find_asset_macro_names, load_assets_registry
from app.rendering.asset_credits import build_asset_credit_scenes


def test_load_assets_registry_and_credits(tmp_path: Path) -> None:
    reg_path = tmp_path / "registry.json"
    reg_path.write_text(
        json.dumps(
            {
                "Alice": [
                    {
                        "name": "logo",
                        "path": "_data/assets/alice/logo.png",
                        "url": "https://a.example",
                        "license": "MIT",
                        "note": "",
                        "generate_command": "uv run python tools/crop_asset.py --in a.psd --out b.png",
                    },
                ],
                "Bob": [
                    {
                        "name": "icon",
                        "path": "_data/assets/bob/icon.png",
                        "url": "https://b.example",
                        "license": "CC BY",
                        "note": "CC BY",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    registry = load_assets_registry(reg_path)
    used = {"icon", "logo"}
    scenes = build_asset_credit_scenes(used_asset_names=used, registry=registry)
    assert len(scenes) == 2
    assert scenes[0].id == "credits_1"
    assert scenes[0].speaker == "zundamon"
    assert "Alice" in scenes[0].body_tex
    assert r"\url{https://a.example}" in scenes[0].body_tex
    assert "Bob" in scenes[1].body_tex
    assert r"\url{https://b.example}" in scenes[1].body_tex
    assert "ライセンス" in scenes[1].body_tex
    assert "CC BY" in scenes[1].body_tex


def test_find_asset_macro_names() -> None:
    body = r"""
Some text
\Asset{logo}
\Asset{ icon }
\Asset{}
"""
    assert find_asset_macro_names(body) == {"logo", "icon"}
