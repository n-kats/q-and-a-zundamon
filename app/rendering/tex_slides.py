from __future__ import annotations

from pathlib import Path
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


def sanitize_tex_source(s: str) -> str:
    """
    Remove control characters that can break LuaLaTeX parsing.
    Keep common whitespace (\\n, \\r, \\t).
    """
    return "".join(ch for ch in s if (ch in "\n\r\t") or (ord(ch) >= 32 and ord(ch) != 127))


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


def _slides_template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "templates" / "tex" / "slides.tex.j2"


def _render_slides_tex(
    *,
    frames: list[dict[str, object]],
    paper_title: str,
    paper_authors: str,
    paper_url: str,
    questions: list[str],
) -> str:
    template_path = _slides_template_path()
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
    return template.render(
        frames=frames,
        paper_title=paper_title,
        paper_authors=paper_authors,
        paper_url=paper_url,
        questions=questions,
    )


def _build_frames(script: Script) -> tuple[list[dict[str, object]], list[str], str, str, str]:
    paper_title = tex_escape(sanitize_tex_source(script.paper.title))
    paper_authors = tex_escape(sanitize_tex_source(script.paper.authors))
    paper_url = tex_escape(sanitize_tex_source(_arxiv_label(script.paper.url)))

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

    questions_raw = [sanitize_tex_source(q.strip()) for q in script.questions if q.strip()] or _derive_questions_from_dialogue()
    questions = [tex_escape(q) for q in questions_raw]

    frames: list[dict[str, object]] = []
    for scene in script.scenes:
        left_face = speaker_face_asset_name(scene.left_character) if scene.left_character is not None else None
        right_face = speaker_face_asset_name(scene.right_character) if scene.right_character is not None else None
        dialogue = sanitize_tex_source(scene.dialogue)
        body_tex = sanitize_tex_source(scene.body_tex) if scene.body_tex else r"\vspace{0pt}"
        frames.append(
            {
                "speaker": scene.speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "show_sidebar_card": bool(getattr(scene, "show_sidebar_card", True)),
                "tag": (getattr(scene, "tag", "") or "").strip(),
                "sidebar_headline": (getattr(scene, "sidebar_headline", "") or "").strip(),
                "sidebar_card_mode": (getattr(scene, "sidebar_card_mode", "list") or "list").strip(),
                "sidebar_question_index": getattr(scene, "sidebar_question_index", None),
                "sidebar_question_short": (getattr(scene, "sidebar_question_short", "") or "").strip(),
                "left_face": left_face,
                "right_face": right_face,
            }
        )
    return frames, questions, paper_title, paper_authors, paper_url


def write_article_tex(script: Script, tex_path: Path) -> None:
    tex_path.parent.mkdir(parents=True, exist_ok=True)

    frames, questions, paper_title, paper_authors, paper_url = _build_frames(script)
    document = _render_slides_tex(
        frames=frames,
        paper_title=paper_title,
        paper_authors=paper_authors,
        paper_url=paper_url,
        questions=questions,
    )
    tex_path.write_text(document, encoding="utf-8")


def write_slides_tex(script: Script, tex_path: Path) -> None:
    write_article_tex(script, tex_path=tex_path)


class TeXCompileError(RuntimeError):
    pass


def _tail_text(path: Path, *, max_bytes: int = 16_000) -> str | None:
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return None
    if size <= 0:
        return ""
    read_size = min(size, max_bytes)
    with path.open("rb") as f:
        f.seek(-read_size, 2)
        data = f.read(read_size)
    return data.decode("utf-8", errors="replace")


def _extract_latex_error_summary(log_text: str) -> str | None:
    """
    Extract a short, human-friendly TeX error summary from a .log tail.
    Intended for UI/log display; not a full parser.
    """
    if not log_text:
        return None

    lines = [ln.rstrip() for ln in log_text.splitlines() if ln.strip()]
    for i in range(len(lines) - 1, -1, -1):
        ln = lines[i]
        if ln.startswith("! "):
            parts = [ln]
            if i + 1 < len(lines) and lines[i + 1].lstrip().startswith("l."):
                parts.append(lines[i + 1].lstrip())
            return " ".join(parts)
    return None


def _latexmk_cmd(*, tex_path: Path, out_dir: Path) -> tuple[list[str], Path]:
    cwd = tex_path.parent.resolve()
    output_dir = out_dir.resolve()
    cmd = [
        "latexmk",
        "-lualatex",
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-output-directory=" + str(output_dir),
        str(tex_path.name),
    ]
    return cmd, cwd


def compile_lualatex(tex_path: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd, cwd = _latexmk_cmd(tex_path=tex_path, out_dir=out_dir)
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if proc.returncode != 0:
        out_log = out_dir / f"{tex_path.stem}.log"
        cwd_log = cwd / f"{tex_path.stem}.log"
        log_path = out_log if out_log.exists() else cwd_log

        log_tail = _tail_text(log_path) or ""
        stdout_tail = (proc.stdout or "")[-2000:]
        stderr_tail = (proc.stderr or "")[-2000:]
        summary = _extract_latex_error_summary(log_tail) or _extract_latex_error_summary(stdout_tail) or _extract_latex_error_summary(stderr_tail)
        detail_path = out_dir / "latexmk_error.txt"
        detail_path.write_text(
            "\n".join(
                [
                    f"latexmk exit={proc.returncode}",
                    f"cwd={cwd}",
                    f"tex={tex_path}",
                    f"out_dir={out_dir}",
                    f"log={log_path}",
                    (f"error={summary}" if summary else "error=(see log)"),
                    ("--- latexmk stdout (tail) ---\n" + stdout_tail.rstrip() if stdout_tail.strip() else "").rstrip(),
                    ("--- latexmk stderr (tail) ---\n" + stderr_tail.rstrip() if stderr_tail.strip() else "").rstrip(),
                    ("--- TeX log (tail) ---\n" + log_tail.rstrip() if log_tail.strip() else "").rstrip(),
                    "",
                ]
            ),
            encoding="utf-8",
        )
        raise TeXCompileError(
            f"TeX compile failed (latexmk exit={proc.returncode}). "
            f"{summary or '(see log)'} "
            f"See {detail_path} and {log_path}."
        )
    pdf_path = out_dir / (tex_path.stem + ".pdf")
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)
    return pdf_path
