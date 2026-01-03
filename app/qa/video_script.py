from __future__ import annotations

from collections.abc import Iterable

from ..domain.models import PdfCropAsset, Scene, Script
from ..rendering.tex_slides import tex_escape
from .models import AnswerSet, QuestionSet


def _first_ev_asset_name(question_id: str) -> str:
    return f"qa_{question_id}_ev1"


def _unique_id(existing: set[str], base: str) -> str:
    candidate = base
    i = 2
    while candidate in existing:
        candidate = f"{base}_{i}"
        i += 1
    existing.add(candidate)
    return candidate


def _build_body_tex_overview(*, overview: AnswerSet, paper_title: str) -> str:
    bullets = [b.strip() for b in overview.overview.summary_bullets if b.strip()]
    keywords = [k.strip() for k in overview.overview.keywords if k.strip()]

    bullets_tex = "\n".join([rf"\item {tex_escape(b)}" for b in bullets[:5]]) or r"\item （概要生成に失敗）"
    keywords_tex = " / ".join([tex_escape(k) for k in keywords[:8]]) or "（キーワード未生成）"
    title = tex_escape(paper_title)
    return "\n".join(
        [
            rf"{{\Large 概要}}\par\bigskip",
            rf"{{\bfseries {title}}}\par\medskip",
            r"\small",
            r"\begin{itemize}",
            bullets_tex,
            r"\end{itemize}",
            r"\vfill",
            rf"\footnotesize キーワード: {keywords_tex}",
        ]
    )


def _build_body_tex_question(*, idx: int, qid: str, question: str, expected_output: str, checklist: Iterable[str], ev_label: str) -> str:
    checklist_items = [c.strip() for c in checklist if c.strip()]
    checklist_tex = "\n".join([rf"\item {tex_escape(c)}" for c in checklist_items[:6]]) or r"\item （チェック項目なし）"
    q_tex = tex_escape(question.strip())
    expected = tex_escape(expected_output)
    return "\n".join(
        [
            rf"{{\Large 第{idx}問}}\par",
            rf"\vspace{{1.2ex}}",
            rf"{{\large {q_tex}}}\par",
            rf"\vspace{{1.0ex}}",
            rf"\small 想定アウトプット: {expected}\par",
            rf"\vspace{{0.8ex}}",
            r"\small",
            r"{\bfseries 自己チェック}\par",
            r"\begin{itemize}",
            checklist_tex,
            r"\end{itemize}",
            r"\vfill",
            rf"\footnotesize 根拠（例）: \texttt{{{tex_escape(ev_label)}}}\par",
            rf"\vspace{{0.6ex}}",
            rf"\includegraphics[width=0.98\linewidth]{{assets/{ev_label}.png}}",
        ]
    )


def _build_body_tex_hints(*, hints: list[str]) -> str:
    hints_clean = [h.strip() for h in hints if h.strip()]
    hints_tex = "\n".join([rf"\item {tex_escape(h)}" for h in hints_clean[:3]]) or r"\item （ヒント未生成）"
    return "\n".join(
        [
            r"{\Large ヒント}\par\bigskip",
            r"\small",
            r"\begin{itemize}",
            hints_tex,
            r"\end{itemize}",
        ]
    )


def build_script_for_qa_overview_questions_hints(
    *,
    base_script: Script,
    question_set: QuestionSet,
    answer_set: AnswerSet,
) -> Script:
    scenes: list[Scene] = []
    existing_ids: set[str] = set()

    # Keep the very first scene as intro if present; otherwise start fresh.
    if base_script.scenes:
        scenes.append(base_script.scenes[0])
        existing_ids.add(base_script.scenes[0].id)
    else:
        intro = Scene(
            id="intro",
            tag="導入",
            speaker="zundamon",
            dialogue="この論文をもとに、Q&Aをやっていくのだ。",
            body_tex=r"\centering {\LARGE 論文Q\&A}\par\bigskip {\large まずは概要からなのだ。}",
        )
        scenes.append(intro)
        existing_ids.add(intro.id)

    overview_id = _unique_id(existing_ids, "qa_overview")
    scenes.append(
        Scene(
            id=overview_id,
            tag="概要",
            speaker="zundamon",
            dialogue="まずは論文の概要をつかむのだ。",
            body_tex=_build_body_tex_overview(overview=answer_set, paper_title=base_script.paper.title),
            show_sidebar_card=False,
        )
    )

    # Order by difficulty 1 -> 2 -> 3.
    ordered = sorted(question_set.questions, key=lambda q: q.difficulty)

    assets: dict[str, object] = dict(base_script.assets)
    for i, q in enumerate(ordered, start=1):
        ev = q.evidence[0]
        ev_name = _first_ev_asset_name(q.id)
        assets.setdefault(
            ev_name,
            PdfCropAsset(
                type="pdf_crop",
                source={"kind": "upload", "file": "paper.pdf"},
                page=ev.page,
                bbox=(float(ev.bbox[0]), float(ev.bbox[1]), float(ev.bbox[2]), float(ev.bbox[3])),
                label=ev.kind,
                number=None,
            ),
        )

        q_scene_id = _unique_id(existing_ids, f"qa_{q.id}_q")
        scenes.append(
            Scene(
                id=q_scene_id,
                tag="模範解答",
                speaker="zundamon",
                dialogue=f"第{i}問なのだ。{q.question}",
                body_tex=_build_body_tex_question(
                    idx=i,
                    qid=q.id,
                    question=q.question,
                    expected_output=q.expected_output,
                    checklist=q.answer_checklist,
                    ev_label=ev_name,
                ),
                show_sidebar_card=True,
            )
        )
        hint_scene_id = _unique_id(existing_ids, f"qa_{q.id}_hint")
        scenes.append(
            Scene(
                id=hint_scene_id,
                tag="模範解答",
                speaker="zundamon",
                dialogue="ヒントを出すのだ。",
                body_tex=_build_body_tex_hints(hints=q.hints),
                show_sidebar_card=True,
            )
        )

    # Keep the rest of the base script scenes (e.g., closing) after the generated segment.
    if len(base_script.scenes) >= 2:
        for s in base_script.scenes[1:]:
            sid = s.id
            if sid in existing_ids:
                sid = _unique_id(existing_ids, sid)
                s = s.model_copy(update={"id": sid})
            else:
                existing_ids.add(sid)
            scenes.append(s)

    preview_until = scenes[-1].id
    # Prefer stopping preview at the last hint if present.
    for s in reversed(scenes):
        if s.id.endswith("_hint"):
            preview_until = s.id
            break

    updated = base_script.model_copy(
        update={
            "assets": assets,
            "questions": [q.question.strip() for q in ordered],
            "scenes": scenes,
            "segments": base_script.segments.model_copy(update={"preview_until_scene_id": preview_until}),
        }
    )
    return updated
