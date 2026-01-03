"""Question-generation strategies (A/C/etc).

Each strategy is a thin orchestrator around prompts + LLM call + validation.
"""

from __future__ import annotations

from collections.abc import Callable

from .a_single_pass_images import run_a_single_pass_images
from ..models import QuestionSet


StrategyFn = Callable[..., QuestionSet]


def get_strategies() -> dict[str, StrategyFn]:
    return {
        "a_single_pass_images": run_a_single_pass_images,
    }
