from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.tools import pdf_tools


def test_get_tool_specs_has_expected_names() -> None:
    names = [t["function"]["name"] for t in pdf_tools.get_tool_specs()]
    assert set(names) >= {"render_pdf_page", "crop_pdf_bbox", "purge_cache"}


def test_dispatch_purge_cache_pdf(tmp_path: Path) -> None:
    cache_dir = tmp_path / "_cache"
    downloads = cache_dir / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "dummy.txt").write_text("x", encoding="utf-8")

    settings = Settings(
        sessions_dir=str(tmp_path / "_data" / "prod" / "storage"),
        cache_dir=str(cache_dir),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url="http://example.invalid",
        app_port=8000,
        app_host="127.0.0.1",
    )
    res = pdf_tools.dispatch_tool_call("purge_cache", {"mode": "pdf"}, settings=settings)
    assert res.ok
    assert not downloads.exists()


def test_dispatch_purge_cache_all(tmp_path: Path) -> None:
    cache_dir = tmp_path / "_cache"
    (cache_dir / "uploads").mkdir(parents=True)
    (cache_dir / "pages").mkdir(parents=True)

    settings = Settings(
        sessions_dir=str(tmp_path / "_data" / "prod" / "storage"),
        cache_dir=str(cache_dir),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url="http://example.invalid",
        app_port=8000,
        app_host="127.0.0.1",
    )
    res = pdf_tools.dispatch_tool_call("purge_cache", {"mode": "all"}, settings=settings)
    assert res.ok
    assert not cache_dir.exists()
