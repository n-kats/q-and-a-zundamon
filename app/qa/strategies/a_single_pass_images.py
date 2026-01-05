from __future__ import annotations
from dataclasses import dataclass

from ..controls import GenerationControlsBundle
from ..models import QuestionSet
from ..prompts import build_question_drafting_instructions
from ..validation import validate_question_set
from ...integrations.llm_client import LlmClient
from .images_input import PageImage, build_responses_input


@dataclass(frozen=True)
class ImageSinglePassParams:
    max_pages: int = 32


def run_a_single_pass_images(
    *,
    paper_title: str,
    pages: list[PageImage],
    params: ImageSinglePassParams = ImageSinglePassParams(),
    controls: GenerationControlsBundle = GenerationControlsBundle(),
    llm: LlmClient,
) -> QuestionSet:
    if len(pages) > params.max_pages:
        raise ValueError(f"too many pages: {len(pages)} > max_pages={params.max_pages}")

    total_bytes = sum(p.path.stat().st_size for p in pages)
    if total_bytes > controls.budget.max_total_image_bytes:
        raise ValueError(
            f"total image bytes too large: {total_bytes} > max_total_image_bytes={controls.budget.max_total_image_bytes}"
        )

    instructions = build_question_drafting_instructions(paper_title=paper_title)
    inp = build_responses_input(instructions=instructions, pages=pages)
    qs = llm.parse_model_from_input(
        input=inp,
        timeout_s=controls.budget.timeout_s,
        model=QuestionSet,
        operation="qa_questions",
    )
    validate_question_set(qs)
    return qs
