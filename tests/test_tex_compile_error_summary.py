from __future__ import annotations

from pathlib import Path

from app.rendering.tex_slides import _extract_latex_error_summary, _latexmk_cmd, _tail_text, sanitize_tex_source


def test_extract_latex_error_summary_includes_line_number() -> None:
    log_tail = "\n".join(
        [
            "Some preamble",
            "! LaTeX Error: File `assets/foo.png' not found.",
            "l.42 \\Asset{foo}",
            "Some more",
        ]
    )
    assert (
        _extract_latex_error_summary(log_tail)
        == "! LaTeX Error: File `assets/foo.png' not found. l.42 \\Asset{foo}"
    )


def test_extract_latex_error_summary_prefers_last_error() -> None:
    log_tail = "\n".join(
        [
            "! LaTeX Error: First thing.",
            "l.10 test",
            "noise",
            "! LaTeX Error: Second thing.",
            "l.99 test2",
        ]
    )
    assert _extract_latex_error_summary(log_tail) == "! LaTeX Error: Second thing. l.99 test2"


def test_extract_latex_error_summary_empty() -> None:
    assert _extract_latex_error_summary("") is None
    assert _extract_latex_error_summary("just noise\nno bang lines") is None


def test_tail_text_reads_end(tmp_path) -> None:
    p = tmp_path / "big.log"
    p.write_text(("x" * 50_000) + "THE_END", encoding="utf-8")
    assert _tail_text(p, max_bytes=1024) is not None
    assert "THE_END" in (_tail_text(p, max_bytes=1024) or "")


def test_sanitize_tex_source_strips_control_chars() -> None:
    assert sanitize_tex_source("ok\x02ng") == "okng"


def test_latexmk_cmd_uses_absolute_output_dir_and_cwd(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "build").mkdir()

    tex_path = Path("build/slides.tex")
    out_dir = Path("build")

    cmd, cwd = _latexmk_cmd(tex_path=tex_path, out_dir=out_dir)
    assert cwd == (tmp_path / "build").resolve()
    assert f"-output-directory={(tmp_path / 'build').resolve()}" in cmd
