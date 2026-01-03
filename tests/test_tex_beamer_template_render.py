from __future__ import annotations

from app.domain.models import Script
from app.rendering.tex_beamer import write_beamer_tex


def test_write_beamer_tex_renders_template_without_jinja_tex_conflicts(tmp_path) -> None:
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
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert tex.splitlines()[0].startswith(r"\documentclass")
    assert r"\detokenize{#1}" in tex
    assert r"\begin{frame}[plain,t]" in tex
    assert "<< frames >>" not in tex
