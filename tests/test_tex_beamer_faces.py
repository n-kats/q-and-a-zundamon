from __future__ import annotations

import re

from app.domain.models import Script
from app.rendering.tex_beamer import write_beamer_tex


def test_write_beamer_tex_includes_speaker_face_asset(tmp_path) -> None:
    script = Script.model_validate(
        {
            "paper": {"title": "t", "authors": "a", "url": ""},
            "assets": {},
            "scenes": [
                {
                    "id": "s1",
                    "left_character": "metan",
                    "right_character": "tsumugi",
                    "speaker": "zundamon",
                    "dialogue": "hello",
                    "body_tex": "",
                }
            ],
        }
    )
    out = tmp_path / "slides.tex"
    write_beamer_tex(script, tex_path=out)
    tex = out.read_text(encoding="utf-8")
    assert re.search(
        r"\\DialogueBar\{[\s\S]*?ZundaGreen[\s\S]*?\}"
        r"\{[\s\S]*?hello[\s\S]*?\}"
        r"\{[\s\S]*?metan_sakamoto_ahiru[\s\S]*?\}"
        r"\{[\s\S]*?tsumugi_sakamoto_ahiru[\s\S]*?\}",
        tex,
    )
    assert r"\reflectbox" in tex
