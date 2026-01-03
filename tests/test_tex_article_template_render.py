from __future__ import annotations

from app.domain.models import Script
from app.rendering.tex_slides import write_article_tex


def test_write_article_tex_renders_article_document(tmp_path) -> None:
    script = Script.model_validate(
        {
            "paper": {"title": "Paper", "authors": "A, B", "url": "https://arxiv.org/abs/2512.24957"},
            "assets": {},
            "questions": [],
            "scenes": [
                {
                    "id": "s1",
                    "speaker": "zundamon",
                    "dialogue": "hi",
                    "body_tex": r"\vspace{0pt}",
                    "show_sidebar_card": True,
                }
            ],
        }
    )
    out = tmp_path / "slides.tex"
    write_article_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert tex.splitlines()[0].startswith(r"\documentclass{article}")
    assert r"\geometry{paperwidth=160mm,paperheight=90mm,margin=0pt,noheadfoot}" in tex
    assert r"\begin{frame}" not in tex


def test_write_article_tex_emits_newpage_between_scenes(tmp_path) -> None:
    script = Script.model_validate(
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
                },
                {
                    "id": "s2",
                    "speaker": "metan",
                    "dialogue": "yo",
                    "body_tex": "",
                    "show_sidebar_card": True,
                },
            ],
        }
    )
    out = tmp_path / "slides.tex"
    write_article_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert tex.count(r"\newpage") == 1

