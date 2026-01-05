from __future__ import annotations

from app.domain.models import Script
from app.rendering.tex_slides import write_slides_tex


def _script(
    *,
    show_sidebar_card: bool,
    title: str = "Paper",
    url: str = "https://arxiv.org/abs/2512.24957",
    tag: str = "",
    sidebar_headline: str = "",
    sidebar_card_mode: str | None = None,
    sidebar_question_index: int | None = None,
    sidebar_question_short: str = "",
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
    if sidebar_card_mode is not None:
        scene["sidebar_card_mode"] = sidebar_card_mode
    if sidebar_question_index is not None:
        scene["sidebar_question_index"] = sidebar_question_index
    if sidebar_question_short:
        scene["sidebar_question_short"] = sidebar_question_short
    return Script.model_validate(
        {
            "paper": {"title": title, "authors": "A, B, C, D", "url": url},
            "assets": {},
            "questions": ["What is AMAP?", "How does it plan?"],
            "scenes": [scene],
        }
    )


def test_write_slides_tex_questions_use_custom_bullet_marker(tmp_path) -> None:
    script = _script(show_sidebar_card=True)
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\item[○] What is AMAP?" in tex
    assert r"\item[○] How does it plan?" in tex


def test_write_slides_tex_sidebar_card_can_be_disabled(tmp_path) -> None:
    script = _script(show_sidebar_card=False)
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "質問一覧" not in tex
    assert "What is AMAP?" not in tex


def test_write_slides_tex_includes_tcolorbox_skins_library(tmp_path) -> None:
    script = _script(show_sidebar_card=True)
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert r"\tcbuselibrary{skins}" in tex


def test_write_slides_tex_arxiv_label_includes_abs_id(tmp_path) -> None:
    script = _script(show_sidebar_card=True, url="https://arxiv.org/abs/2512.24957v1")
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "arXiv:2512.24957v1" in tex


def test_write_slides_tex_sidebar_headline_uses_explicit_headline(tmp_path) -> None:
    script = _script(show_sidebar_card=True, sidebar_headline="今日の焦点")
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "今日の焦点" in tex


def test_write_slides_tex_sidebar_headline_prefers_tag(tmp_path) -> None:
    script = _script(show_sidebar_card=True, tag="導入", sidebar_headline="")
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "導入" in tex


def test_write_slides_tex_sidebar_card_blank_mode_renders_empty(tmp_path) -> None:
    script = _script(
        show_sidebar_card=True,
        sidebar_card_mode="blank",
    )
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "質問一覧" not in tex
    assert r"\item[○]" not in tex


def test_write_slides_tex_sidebar_card_current_mode_renders_question_short(tmp_path) -> None:
    script = _script(
        show_sidebar_card=True,
        sidebar_card_mode="current",
        sidebar_question_index=3,
        sidebar_question_short="短い質問？",
    )
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "第3問" in tex
    assert "短い質問？" in tex
    assert "質問一覧" not in tex


def test_write_slides_tex_sidebar_card_list_respects_question_index(tmp_path) -> None:
    script = _script(
        show_sidebar_card=True,
        sidebar_card_mode="list",
        sidebar_question_index=1,
    )
    out = tmp_path / "slides.tex"
    write_slides_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert "質問一覧" in tex
    assert r"\item[○] What is AMAP?" in tex
    assert "How does it plan?" not in tex
