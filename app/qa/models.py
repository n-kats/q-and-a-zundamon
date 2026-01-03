from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


ExpectedOutput = Literal[
    "one_sentence",
    "bullets3",
    "flow_diagram",
    "claim_support_pairs",
    "dimension_check",
]


class Evidence(BaseModel):
    """Human-checkable evidence pointer into the paper."""

    page: int = Field(ge=1, description="1-based page number in the PDF.")
    bbox: list[float] = Field(
        min_length=4,
        max_length=4,
        description="(x1,y1,x2,y2) ratios (0..1), origin top-left, normalized to the rendered page image."
    )
    kind: str | None = Field(default=None, description="equation/figure/table/paragraph/pseudo_code/etc")
    note: str | None = Field(default=None, description="Optional human-readable note to locate the evidence.")


class QuestionItem(BaseModel):
    id: str = Field(min_length=1)
    difficulty: int = Field(ge=1, le=3, description="1..3 (overview -> explained -> needs reading paper)")
    question: str = Field(min_length=1)
    expected_output: ExpectedOutput
    hints: list[str] = Field(min_length=3, max_length=3, description="3-level hints (coarse -> specific)")
    answer_checklist: list[str] = Field(min_length=2, description="Self-check items for the viewer")
    evidence: list[Evidence] = Field(min_length=1)


class QuestionSet(BaseModel):
    """Exactly 3 questions for the current fixed video flow."""

    questions: list[QuestionItem] = Field(min_length=3, max_length=3)


class PaperOverview(BaseModel):
    """Short overview used for the "概要→出題→ヒント" video segment."""

    summary_bullets: list[str] = Field(min_length=3, max_length=5, description="3-5 bullets, Japanese, concise.")
    keywords: list[str] = Field(min_length=3, max_length=8, description="3-8 keywords/terms to anchor the viewer.")


class AnswerItem(BaseModel):
    question_id: str = Field(min_length=1)
    answer: str = Field(min_length=1, description="AI exemplar answer in Japanese.")
    key_points: list[str] = Field(min_length=2, description="2+ key points the viewer should mention.")
    evidence: list[Evidence] = Field(min_length=1)


class AnswerSet(BaseModel):
    overview: PaperOverview
    answers: list[AnswerItem] = Field(min_length=3, max_length=3)
