from __future__ import annotations

from collections import Counter

from .models import AnswerSet, QuestionSet


def _validate_short_lines(*, lines: list[str], max_chars: int, label: str) -> None:
    if len([n for n in lines if (n or "").strip()]) < 1:
        raise ValueError(f"{label} must include 1+ non-empty items when present")
    for i, line in enumerate(lines, start=1):
        s = (line or "").strip()
        if not s:
            raise ValueError(f"{label} includes empty item at {i}")
        if s.count("\n") > 1:
            raise ValueError(f"{label} item must be at most 2 lines: {i}")
        if len(s.replace("\n", "")) > max_chars:
            raise ValueError(f"{label} item must be <= {max_chars} chars (excluding newlines): {i}")


def validate_question_set(question_set: QuestionSet) -> None:
    if len(question_set.questions) != 3:
        raise ValueError("questions must be exactly 3 items")

    ids = [q.id for q in question_set.questions]
    dup_ids = [qid for qid, n in Counter(ids).items() if n > 1]
    if dup_ids:
        raise ValueError(f"duplicate question ids: {dup_ids}")

    difficulties = [q.difficulty for q in question_set.questions]
    counts = Counter(difficulties)
    if sorted(counts.keys()) != [1, 2, 3] or any(n != 1 for n in counts.values()):
        raise ValueError("questions must include exactly one item for each difficulty 1/2/3")

    for q in question_set.questions:
        if not q.question.strip().endswith(("？", "?")):
            raise ValueError(f"question must end with '?' or '？': {q.id}")
        q_short = (q.question_short or "").strip()
        if not q_short:
            raise ValueError(f"question_short must be non-empty: {q.id}")
        if "\n" in q_short or "\r" in q_short:
            raise ValueError(f"question_short must not include newlines: {q.id}")
        if len(q_short) > 40:
            raise ValueError(f"question_short must be <= 40 chars: {q.id}")
        reaction = (q.reaction or "").strip()
        if reaction:
            if reaction.count("\n") > 1:
                raise ValueError(f"reaction must be at most 2 lines: {q.id}")
            if len(reaction.replace("\n", "")) > 60:
                raise ValueError(f"reaction must be <= 60 chars (excluding newlines): {q.id}")
        if len([h for h in q.hints if h.strip()]) != 3:
            raise ValueError(f"hints must be 3 non-empty strings: {q.id}")
        if len(q.evidence) == 0:
            raise ValueError(f"evidence must include at least one item: {q.id}")
        for ev in q.evidence:
            x1, y1, x2, y2 = ev.bbox
            coords = (x1, y1, x2, y2)
            if any(c < 0.0 or c > 1.0 for c in coords):
                raise ValueError(f"bbox coords must be in 0..1: {q.id}")
            if not (x1 < x2 and y1 < y2):
                raise ValueError(f"bbox must satisfy x1<x2 and y1<y2: {q.id}")


def validate_answer_set(answer_set: AnswerSet, *, question_set: QuestionSet) -> None:
    if len(answer_set.answers) != 3:
        raise ValueError("answers must be exactly 3 items")

    narration = answer_set.overview.narration_lines or []
    if narration:
        if len([n for n in narration if (n or "").strip()]) < 3:
            raise ValueError("overview.narration_lines must include 3+ non-empty items when present")
        _validate_short_lines(lines=narration, max_chars=120, label="overview.narration_lines")

    deep_dive = answer_set.overview.deep_dive_slides or []
    if deep_dive:
        if len(deep_dive) < 6:
            raise ValueError("overview.deep_dive_slides must include 6+ items when present")
        if len(deep_dive) > 12:
            raise ValueError("overview.deep_dive_slides must include at most 12 items when present")
        for i, slide in enumerate(deep_dive, start=1):
            title = (slide.title or "").strip()
            if not title:
                raise ValueError(f"overview.deep_dive_slides[{i}].title must be non-empty")
            if len(title) > 30:
                raise ValueError(f"overview.deep_dive_slides[{i}].title must be <= 30 chars")
            if len(slide.dialogue_lines) < 1:
                raise ValueError(f"overview.deep_dive_slides[{i}].dialogue_lines must be 1+ items")
            _validate_short_lines(
                lines=slide.dialogue_lines,
                max_chars=120,
                label=f"overview.deep_dive_slides[{i}].dialogue_lines",
            )
            if len(slide.evidence) < 1:
                raise ValueError(f"overview.deep_dive_slides[{i}].evidence must include at least one item")
            if len(slide.evidence) > 2:
                raise ValueError(f"overview.deep_dive_slides[{i}].evidence must include at most two items")
            for ev in slide.evidence:
                x1, y1, x2, y2 = ev.bbox
                coords = (x1, y1, x2, y2)
                if any(c < 0.0 or c > 1.0 for c in coords):
                    raise ValueError(f"bbox coords must be in 0..1: deep_dive_slides[{i}]")
                if not (x1 < x2 and y1 < y2):
                    raise ValueError(f"bbox must satisfy x1<x2 and y1<y2: deep_dive_slides[{i}]")

    q_ids = [q.id for q in question_set.questions]
    a_ids = [a.question_id for a in answer_set.answers]
    if sorted(a_ids) != sorted(q_ids):
        raise ValueError("answer.question_id must match question ids (same set)")

    for a in answer_set.answers:
        if not a.answer.strip():
            raise ValueError(f"answer must be non-empty: {a.question_id}")
        if len([k for k in a.key_points if k.strip()]) < 2:
            raise ValueError(f"key_points must include 2+ non-empty items: {a.question_id}")
        if len(a.evidence) == 0:
            raise ValueError(f"evidence must include at least one item: {a.question_id}")
        for ev in a.evidence:
            x1, y1, x2, y2 = ev.bbox
            coords = (x1, y1, x2, y2)
            if any(c < 0.0 or c > 1.0 for c in coords):
                raise ValueError(f"bbox coords must be in 0..1: {a.question_id}")
            if not (x1 < x2 and y1 < y2):
                raise ValueError(f"bbox must satisfy x1<x2 and y1<y2: {a.question_id}")
