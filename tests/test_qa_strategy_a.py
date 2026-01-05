from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.qa.controls import GenerationBudget, GenerationControlsBundle
from app.qa.models import Evidence, QuestionItem, QuestionSet
from app.qa.strategies.a_single_pass_images import ImageSinglePassParams, PageImage, run_a_single_pass_images


class _FakeLlm:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def parse_model_from_input(  # type: ignore[override]
        self,
        *,
        input: Any,
        timeout_s: float | None = None,
        model: Any,
        operation: str | None = None,
    ) -> Any:
        self.calls.append(
            {
                "input": input,
                "timeout_s": timeout_s,
                "model": model,
                "operation": operation,
            }
        )
        return QuestionSet(
            questions=[
                QuestionItem(
                    id="q1",
                    difficulty=1,
                    question="a？",
                    question_short="aの要点",
                    reaction="w",
                    expected_output="one_sentence",
                    hints=["h1", "h2", "h3"],
                    answer_checklist=["c1", "c2"],
                    evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2))],
                ),
                QuestionItem(
                    id="q2",
                    difficulty=2,
                    question="b？",
                    question_short="bの要点",
                    reaction="w",
                    expected_output="one_sentence",
                    hints=["h1", "h2", "h3"],
                    answer_checklist=["c1", "c2"],
                    evidence=[Evidence(page=1, bbox=(0.2, 0.2, 0.3, 0.3))],
                ),
                QuestionItem(
                    id="q3",
                    difficulty=3,
                    question="c？",
                    question_short="cの要点",
                    reaction="w",
                    expected_output="one_sentence",
                    hints=["h1", "h2", "h3"],
                    answer_checklist=["c1", "c2"],
                    evidence=[Evidence(page=1, bbox=(0.3, 0.3, 0.4, 0.4))],
                ),
            ]
        )


def test_a_single_pass_images_enforces_budget(tmp_path: Path) -> None:
    pages = []
    for i in range(3):
        p = tmp_path / f"{i+1}.png"
        p.write_bytes(b"x" * 10)
        pages.append(PageImage(page=i + 1, path=p))

    llm = _FakeLlm()
    params = ImageSinglePassParams(max_pages=2)
    with pytest.raises(ValueError, match="too many pages"):
        run_a_single_pass_images(paper_title="t", pages=pages, params=params, llm=llm)


def test_a_single_pass_images_passes_runtime_options(tmp_path: Path) -> None:
    p = tmp_path / "1.png"
    p.write_bytes(b"x" * 10)
    pages = [PageImage(page=1, path=p)]

    llm = _FakeLlm()
    controls = GenerationControlsBundle(
        budget=GenerationBudget(max_output_tokens=123, timeout_s=4.5),
    )
    run_a_single_pass_images(paper_title="t", pages=pages, controls=controls, llm=llm)

    assert llm.calls
    assert llm.calls[-1]["timeout_s"] == 4.5
