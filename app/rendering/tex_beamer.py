from __future__ import annotations

from pathlib import Path
import os
import subprocess

from jinja2 import Environment, FileSystemLoader

from ..domain.models import Script
from ..core.speaker_faces import speaker_face_asset_name


_LATEX_SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def tex_escape(s: str) -> str:
    return "".join(_LATEX_SPECIALS.get(ch, ch) for ch in s)


def _arxiv_label(url: str) -> str:
    if not url:
        return ""
    marker = "arxiv.org/abs/"
    lower = url.lower()
    idx = lower.find(marker)
    if idx == -1:
        return url
    arxiv_id = url[idx + len(marker) :]
    return "arXiv:" + arxiv_id


def _beamer_template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "tex" / "beamer_slides.tex.j2"

def _article_template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "tex" / "article_slides.tex.j2"


def _render_beamer_tex(
    *,
    frames: list[dict[str, object]],
    paper_title: str,
    paper_url: str,
    questions: list[str],
) -> str:
    template_path = _beamer_template_path()
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=False,
        # Avoid collisions with LaTeX macro args like "{#1}" (Jinja2 default comment start is "{#").
        block_start_string="<%",
        block_end_string="%>",
        variable_start_string="<<",
        variable_end_string=">>",
        comment_start_string="<#",
        comment_end_string="#>",
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["tex_escape"] = tex_escape
    template = env.get_template(template_path.name)
    return template.render(frames=frames, paper_title=paper_title, paper_url=paper_url, questions=questions)


def _render_article_tex(
    *,
    frames: list[dict[str, object]],
    paper_title: str,
    paper_url: str,
    questions: list[str],
) -> str:
    template_path = _article_template_path()
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=False,
        # Avoid collisions with LaTeX macro args like "{#1}" (Jinja2 default comment start is "{#").
        block_start_string="<%",
        block_end_string="%>",
        variable_start_string="<<",
        variable_end_string=">>",
        comment_start_string="<#",
        comment_end_string="#>",
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["tex_escape"] = tex_escape
    template = env.get_template(template_path.name)
    return template.render(frames=frames, paper_title=paper_title, paper_url=paper_url, questions=questions)


def write_beamer_tex(script: Script, tex_path: Path) -> None:
    tex_path.parent.mkdir(parents=True, exist_ok=True)

    paper_title = tex_escape(script.paper.title)
    paper_url = tex_escape(_arxiv_label(script.paper.url))

    def _derive_questions_from_dialogue() -> list[str]:
        out: list[str] = []
        for scene in script.scenes:
            for line in scene.dialogue.splitlines():
                raw = line.strip()
                if not raw:
                    continue
                for mark in ["？", "?"]:
                    if mark not in raw:
                        continue
                    head = raw.split(mark, 1)[0].strip()
                    if not head:
                        continue
                    q = head + mark
                    if q not in out:
                        out.append(q)
                    break
        return out

    questions_raw = [q.strip() for q in script.questions if q.strip()] or _derive_questions_from_dialogue()
    questions = [tex_escape(q) for q in questions_raw]

    frames: list[dict[str, object]] = []
    for scene in script.scenes:
        left_face = speaker_face_asset_name(scene.left_character) if scene.left_character is not None else None
        right_face = speaker_face_asset_name(scene.right_character) if scene.right_character is not None else None
        dialogue = scene.dialogue
        body_tex = scene.body_tex or r"\vspace{0pt}"
        frames.append(
            {
                "speaker": scene.speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "show_sidebar_card": bool(getattr(scene, "show_sidebar_card", False)),
                "tag": (getattr(scene, "tag", "") or "").strip(),
                "sidebar_headline": (getattr(scene, "sidebar_headline", "") or "").strip(),
                "left_face": left_face,
                "right_face": right_face,
            }
        )
    document = _render_beamer_tex(frames=frames, paper_title=paper_title, paper_url=paper_url, questions=questions)
    tex_path.write_text(document, encoding="utf-8")


def write_article_tex(script: Script, tex_path: Path) -> None:
    tex_path.parent.mkdir(parents=True, exist_ok=True)

    paper_title = tex_escape(script.paper.title)
    paper_url = tex_escape(_arxiv_label(script.paper.url))

    def _derive_questions_from_dialogue() -> list[str]:
        out: list[str] = []
        for scene in script.scenes:
            for line in scene.dialogue.splitlines():
                raw = line.strip()
                if not raw:
                    continue
                for mark in ["？", "?"]:
                    if mark not in raw:
                        continue
                    head = raw.split(mark, 1)[0].strip()
                    if not head:
                        continue
                    q = head + mark
                    if q not in out:
                        out.append(q)
                    break
        return out

    questions_raw = [q.strip() for q in script.questions if q.strip()] or _derive_questions_from_dialogue()
    questions = [tex_escape(q) for q in questions_raw]

    frames: list[dict[str, object]] = []
    for scene in script.scenes:
        left_face = speaker_face_asset_name(scene.left_character) if scene.left_character is not None else None
        right_face = speaker_face_asset_name(scene.right_character) if scene.right_character is not None else None
        dialogue = scene.dialogue
        body_tex = scene.body_tex or r"\vspace{0pt}"
        frames.append(
            {
                "speaker": scene.speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "show_sidebar_card": bool(getattr(scene, "show_sidebar_card", False)),
                "tag": (getattr(scene, "tag", "") or "").strip(),
                "sidebar_headline": (getattr(scene, "sidebar_headline", "") or "").strip(),
                "left_face": left_face,
                "right_face": right_face,
            }
        )
    document = _render_article_tex(frames=frames, paper_title=paper_title, paper_url=paper_url, questions=questions)
    tex_path.write_text(document, encoding="utf-8")


def write_slides_tex(script: Script, tex_path: Path) -> None:
    """
    Write LaTeX for slides.

    Controlled by SLIDES_TEX_FORMAT env var:
      - "article" (default)
      - "beamer"
      - "article"
    """
    fmt = (os.environ.get("SLIDES_TEX_FORMAT") or "article").strip().lower()
    if fmt == "article":
        write_article_tex(script, tex_path=tex_path)
        return
    if fmt == "beamer":
        write_beamer_tex(script, tex_path=tex_path)
        return
    raise ValueError(f"unknown SLIDES_TEX_FORMAT: {fmt!r}")


def compile_lualatex(tex_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "latexmk",
        "-lualatex",
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-output-directory=" + str(out_dir),
        str(tex_path),
    ]
    subprocess.run(cmd, check=True)
    pdf_path = out_dir / (tex_path.stem + ".pdf")
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)
    return pdf_path
