from __future__ import annotations

from app.domain.models import Script
from app.rendering.tex_beamer import write_beamer_tex


def _script(
    *,
    show_sidebar_card: bool,
    title: str = "Paper",
    url: str = "https://arxiv.org/abs/2512.24957",
    tag: str = "",
    sidebar_headline: str = "",
) -> Script:
    scene: dict[str, object] = {
        "id": "s1",
        "speaker": "zundamon",
        "dialogue": "hi",
        "body_tex": "",
        "show_sidebar_card": show_sidebar_card,
        "sidebar_headline": sidebar_headline,
    }
    if tag:
        scene["tag"] = tag
    return Script.model_validate(
        {
            "paper": {"title": title, "authors": "A, B, C, D", "url": url},
            "assets": {},
            "questions": ["What is AMAP?", "How does it plan?"],
            "scenes": [scene],
        }
    )


def test_write_beamer_tex_questions_use_custom_bullet_marker(tmp_path) -> None:
    script = _script(show_sidebar_card=True)
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\item[○] What is AMAP?" in tex
    assert r"\item[○] How does it plan?" in tex


def test_write_beamer_tex_sidebar_card_can_be_disabled(tmp_path) -> None:
    script = _script(show_sidebar_card=False)
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "質問一覧" not in tex
    assert "What is AMAP?" not in tex


def test_write_beamer_tex_includes_tcolorbox_skins_library(tmp_path) -> None:
    script = _script(show_sidebar_card=True)
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\tcbuselibrary{skins}" in tex


def test_write_beamer_tex_sets_zero_text_margins(tmp_path) -> None:
    script = _script(show_sidebar_card=True)
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\setbeamersize{text margin left=0pt,text margin right=0pt}" in tex
    assert r"\setbeamertemplate{headline}{}" in tex


def test_write_beamer_tex_arxiv_label_includes_abs_id(tmp_path) -> None:
    script = _script(show_sidebar_card=True, url="https://arxiv.org/abs/2512.24957v1")
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "arXiv:2512.24957v1" in tex


def test_write_beamer_tex_sidebar_headline_uses_fallback(tmp_path) -> None:
    script = _script(show_sidebar_card=True, title=("Very Long Title " * 20).strip())
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "今日の焦点" in tex
    assert "Very Long Title" in tex


def test_write_beamer_tex_sidebar_headline_prefers_tag(tmp_path) -> None:
    script = _script(show_sidebar_card=True, tag="導入", sidebar_headline="")
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "導入" in tex
