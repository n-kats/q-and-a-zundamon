from __future__ import annotations

from collections import Counter

from .models import AnswerSet, QuestionSet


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
