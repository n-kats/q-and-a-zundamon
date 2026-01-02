from __future__ import annotations

from pathlib import Path

from app.rendering.pipeline import stage_assets_for_tex


def test_stage_assets_for_tex_copies_pngs_and_clears_dst(tmp_path: Path) -> None:
    rev_assets = tmp_path / "rev_assets"
    build_assets = tmp_path / "build" / "assets"
    rev_assets.mkdir(parents=True)

    (rev_assets / "a.png").write_bytes(b"A")
    (rev_assets / "b.png").write_bytes(b"B")

    build_assets.mkdir(parents=True)
    (build_assets / "stale.png").write_bytes(b"OLD")

    stage_assets_for_tex(rev_assets, build_assets)

    assert not (build_assets / "stale.png").exists()
    assert (build_assets / "a.png").read_bytes() == b"A"
    assert (build_assets / "b.png").read_bytes() == b"B"


def test_stage_assets_for_tex_handles_missing_revision_dir(tmp_path: Path) -> None:
    rev_assets = tmp_path / "missing"
    build_assets = tmp_path / "build" / "assets"

    stage_assets_for_tex(rev_assets, build_assets)
    assert build_assets.exists()
