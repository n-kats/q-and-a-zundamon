from __future__ import annotations

import json
from dataclasses import dataclass

from ..controls import GenerationControlsBundle
from ..models import AnswerSet, QuestionSet
from ..prompts import build_answer_generation_instructions
from ..validation import validate_answer_set
from ...integrations.llm_client import LlmClient
from .images_input import PageImage, build_responses_input


@dataclass(frozen=True)
class ImageSinglePassAnswersParams:
    max_pages: int = 32


def run_a_single_pass_images_answers(
    *,
    paper_title: str,
    question_set: QuestionSet,
    pages: list[PageImage],
    params: ImageSinglePassAnswersParams = ImageSinglePassAnswersParams(),
    controls: GenerationControlsBundle = GenerationControlsBundle(),
    llm: LlmClient,
) -> AnswerSet:
    if len(pages) > params.max_pages:
        raise ValueError(f"too many pages: {len(pages)} > max_pages={params.max_pages}")

    total_bytes = sum(p.path.stat().st_size for p in pages)
    if total_bytes > controls.budget.max_total_image_bytes:
        raise ValueError(
            f"total image bytes too large: {total_bytes} > max_total_image_bytes={controls.budget.max_total_image_bytes}"
        )

    questions_json = json.dumps(question_set.model_dump(), ensure_ascii=False, indent=2)
    instructions = build_answer_generation_instructions(paper_title=paper_title, questions_json=questions_json)
    inp = build_responses_input(instructions=instructions, pages=pages)
    ans = llm.parse_model_from_input(
        input=inp,
        timeout_s=controls.budget.timeout_s,
        model=AnswerSet,
        operation="qa_answers",
    )
    validate_answer_set(ans, question_set=question_set)
    return ans
