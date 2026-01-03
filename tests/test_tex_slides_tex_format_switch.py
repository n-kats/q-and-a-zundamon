from __future__ import annotations

from app.domain.models import Script
from app.rendering.tex_beamer import write_slides_tex


def _script() -> Script:
    return Script.model_validate(
        {
            "paper": {"title": "Paper", "authors": "A, B", "url": "https://arxiv.org/abs/2512.24957"},
            "assets": {},
            "questions": [],
            "scenes": [
                {
                    "id": "s1",
                    "speaker": "zundamon",
                    "dialogue": "hi",
                    "body_tex": "",
                    "show_sidebar_card": True,
                }
            ],
        }
    )


def test_write_slides_tex_default_is_article(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("SLIDES_TEX_FORMAT", raising=False)
    out = tmp_path / "slides.tex"
    write_slides_tex(_script(), tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert tex.splitlines()[0].startswith(r"\documentclass{article}")


def test_write_slides_tex_article_switch(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SLIDES_TEX_FORMAT", "article")
    out = tmp_path / "slides.tex"
    write_slides_tex(_script(), tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert tex.splitlines()[0].startswith(r"\documentclass{article}")


def test_write_slides_tex_beamer_switch(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SLIDES_TEX_FORMAT", "beamer")
    out = tmp_path / "slides.tex"
    write_slides_tex(_script(), tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\documentclass[aspectratio=169]{beamer}" in tex
