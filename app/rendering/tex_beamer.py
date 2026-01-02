from __future__ import annotations

from pathlib import Path
import subprocess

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


def write_beamer_tex(script: Script, tex_path: Path) -> None:
    tex_path.parent.mkdir(parents=True, exist_ok=True)

    paper_title = tex_escape(script.paper.title)
    paper_authors = tex_escape(script.paper.authors)
    paper_url = tex_escape(script.paper.url)

    frames: list[str] = []
    for scene in script.scenes:
        speaker_label = {
            "zundamon": "ずんだもん",
            "metan": "四国めたん",
            "tsumugi": "春日部つむぎ",
        }[scene.speaker]
        speaker_color = {
            "zundamon": "ZundaGreen",
            "metan": "MetanRed",
            "tsumugi": "TsumugiYellow",
        }[scene.speaker]
        speaker_face = speaker_face_asset_name(scene.speaker)
        left_face = speaker_face_asset_name(scene.left_character) if scene.left_character is not None else ""
        right_face = speaker_face_asset_name(scene.right_character) if scene.right_character is not None else ""

        dialogue = tex_escape(scene.dialogue)
        body_tex = scene.body_tex or r"\vspace{0pt}"
        frames.append(
            "\n".join(
                [
                    r"\begin{frame}[t]",
                    rf"\SpeakerLabel{{{speaker_color}}}{{{tex_escape(speaker_label)}}}",
                    rf"\MainArea{{{body_tex}}}",
                    r"\vfill",
                    rf"\BottomBar{{{left_face}}}{{{right_face}}}{{{speaker_color}}}{{{dialogue}}}{{{speaker_face}}}",
                    r"\end{frame}",
                ]
            )
        )

    document = "\n".join(
        [
            r"\documentclass[aspectratio=169]{beamer}",
            r"\usepackage{luatexja}",
            r"\usepackage{luatexja-fontspec}",
            r"\setmainfont{Noto Sans CJK JP}",
            r"\setsansfont{Noto Sans CJK JP}",
            r"\usepackage{graphicx}",
            r"\usepackage{xcolor}",
            r"\usepackage{hyperref}",
            r"\usepackage{tcolorbox}",
            r"\hypersetup{hidelinks}",
            r"\definecolor{ZundaGreen}{HTML}{2E7D32}",
            r"\definecolor{MetanRed}{HTML}{C62828}",
            r"\definecolor{TsumugiYellow}{HTML}{F9A825}",
            r"\setbeamertemplate{navigation symbols}{}",
            r"\setbeamertemplate{headline}{%",
            r"  \begin{beamercolorbox}[wd=\paperwidth,ht=3.2ex,dp=1.2ex,leftskip=1.2ex,rightskip=1.2ex]{section in head/foot}%",
            rf"    \scriptsize {paper_title} \quad {paper_authors} \quad \url{{{paper_url}}}%",
            r"  \end{beamercolorbox}%",
            r"}",
            r"\newcommand{\Asset}[1]{\includegraphics[width=\linewidth]{assets/#1.png}}",
            r"\newcommand{\SpeakerLabel}[2]{%",
            r"  \begin{tcolorbox}[colback=#1!10,colframe=#1!60!black,boxrule=0.6pt,arc=2pt,left=2pt,right=2pt,top=1pt,bottom=1pt,width=0.22\linewidth]",
            r"    \small\bfseries #2",
            r"  \end{tcolorbox}",
            r"}",
            r"\newcommand{\MaybeAsset}[1]{%",
            r"  \if\relax\detokenize{#1}\relax\relax\else\includegraphics[width=\linewidth]{assets/#1.png}\fi",
            r"}",
            r"\newcommand{\BottomBar}[5]{%",
            r"  \begin{minipage}[c]{0.19\linewidth}",
            r"    \MaybeAsset{#1}",
            r"  \end{minipage}",
            r"  \hfill",
            r"  \begin{minipage}[c]{0.60\linewidth}",
            r"    \begin{tcolorbox}[colback=black!3,colframe=#3!60!black,boxrule=0.8pt,arc=3pt,left=6pt,right=6pt,top=4pt,bottom=4pt]",
            r"      \begin{minipage}[c]{0.16\linewidth}",
            r"        \MaybeAsset{#5}",
            r"      \end{minipage}",
            r"      \hfill",
            r"      \begin{minipage}[c]{0.80\linewidth}",
            r"        \large #4",
            r"      \end{minipage}",
            r"    \end{tcolorbox}",
            r"  \end{minipage}",
            r"  \hfill",
            r"  \begin{minipage}[c]{0.19\linewidth}",
            r"    \MaybeAsset{#2}",
            r"  \end{minipage}",
            r"}",
            r"\newcommand{\Dialogue}[2]{%",
            r"  \begin{tcolorbox}[colback=black!3,colframe=#1!60!black,boxrule=0.8pt,arc=3pt,left=6pt,right=6pt,top=4pt,bottom=4pt]",
            r"    \large #2",
            r"  \end{tcolorbox}",
            r"}",
            r"\newcommand{\MainArea}[1]{%",
            r"  \vspace{0.5ex}",
            r"  \begin{tcolorbox}[colback=white,colframe=black!10,boxrule=0.6pt,arc=4pt,left=8pt,right=8pt,top=6pt,bottom=6pt,height=0.68\textheight]",
            r"    #1",
            r"  \end{tcolorbox}",
            r"}",
            r"\begin{document}",
            *frames,
            r"\end{document}",
            "",
        ]
    )

    tex_path.write_text(document, encoding="utf-8")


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
