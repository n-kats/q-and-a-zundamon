from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.domain.models import Script
from app.qa.controls import GenerationBudget, GenerationControlsBundle
from app.qa.models import AnswerItem, AnswerSet, Evidence, PaperOverview, QuestionItem, QuestionSet
from app.qa.strategies.a_single_pass_images_answers import (
    ImageSinglePassAnswersParams,
    run_a_single_pass_images_answers,
)
from app.qa.strategies.images_input import PageImage
from app.qa.video_script import build_script_for_qa_overview_questions_hints


def _sample_qs() -> QuestionSet:
    return QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="a？",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2), kind="paragraph", note=None)],
            ),
            QuestionItem(
                id="q2",
                difficulty=2,
                question="b？",
                expected_output="bullets3",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=2, bbox=(0.2, 0.2, 0.3, 0.3), kind="figure", note=None)],
            ),
            QuestionItem(
                id="q3",
                difficulty=3,
                question="c？",
                expected_output="claim_support_pairs",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=3, bbox=(0.3, 0.3, 0.4, 0.4), kind=None, note=None)],
            ),
        ]
    )


class _FakeLlm:
    def __init__(self, *, out: Any) -> None:
        self.calls: list[dict[str, Any]] = []
        self._out = out

    def parse_model_from_input(  # type: ignore[override]
        self,
        *,
        input: Any,
        timeout_s: float | None = None,
        model: Any,
    ) -> Any:
        self.calls.append({"input": input, "timeout_s": timeout_s, "model": model})
        return self._out


def test_a_single_pass_images_answers_enforces_budget(tmp_path: Path) -> None:
    pages = []
    for i in range(3):
        p = tmp_path / f"{i+1}.png"
        p.write_bytes(b"x" * 10)
        pages.append(PageImage(page=i + 1, path=p))

    qs = _sample_qs()
    out = AnswerSet(
        overview=PaperOverview(summary_bullets=["s1", "s2", "s3"], keywords=["k1", "k2", "k3"]),
        answers=[
            AnswerItem(question_id="q1", answer="a", key_points=["p1", "p2"], evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2))]),
            AnswerItem(question_id="q2", answer="b", key_points=["p1", "p2"], evidence=[Evidence(page=2, bbox=(0.2, 0.2, 0.3, 0.3))]),
            AnswerItem(question_id="q3", answer="c", key_points=["p1", "p2"], evidence=[Evidence(page=3, bbox=(0.3, 0.3, 0.4, 0.4))]),
        ],
    )
    llm = _FakeLlm(out=out)
    params = ImageSinglePassAnswersParams(max_pages=2)
    with pytest.raises(ValueError, match="too many pages"):
        run_a_single_pass_images_answers(paper_title="t", question_set=qs, pages=pages, params=params, llm=llm)


def test_a_single_pass_images_answers_passes_timeout(tmp_path: Path) -> None:
    p = tmp_path / "1.png"
    p.write_bytes(b"x" * 10)
    pages = [PageImage(page=1, path=p)]

    qs = _sample_qs()
    out = AnswerSet(
        overview=PaperOverview(summary_bullets=["s1", "s2", "s3"], keywords=["k1", "k2", "k3"]),
        answers=[
            AnswerItem(question_id="q1", answer="a", key_points=["p1", "p2"], evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2))]),
            AnswerItem(question_id="q2", answer="b", key_points=["p1", "p2"], evidence=[Evidence(page=2, bbox=(0.2, 0.2, 0.3, 0.3))]),
            AnswerItem(question_id="q3", answer="c", key_points=["p1", "p2"], evidence=[Evidence(page=3, bbox=(0.3, 0.3, 0.4, 0.4))]),
        ],
    )
    llm = _FakeLlm(out=out)
    controls = GenerationControlsBundle(budget=GenerationBudget(timeout_s=7.0))
    run_a_single_pass_images_answers(paper_title="t", question_set=qs, pages=pages, controls=controls, llm=llm)
    assert llm.calls[-1]["timeout_s"] == 7.0


def test_build_script_for_qa_overview_questions_hints_wires_assets_and_preview_segment() -> None:
    qs = _sample_qs()
    ans = AnswerSet(
        overview=PaperOverview(summary_bullets=["s1", "s2", "s3"], keywords=["k1", "k2", "k3"]),
        answers=[
            AnswerItem(question_id="q1", answer="a", key_points=["p1", "p2"], evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2))]),
            AnswerItem(question_id="q2", answer="b", key_points=["p1", "p2"], evidence=[Evidence(page=2, bbox=(0.2, 0.2, 0.3, 0.3))]),
            AnswerItem(question_id="q3", answer="c", key_points=["p1", "p2"], evidence=[Evidence(page=3, bbox=(0.3, 0.3, 0.4, 0.4))]),
        ],
    )
    base = Script.model_validate(
        {
            "paper": {"title": "t", "authors": "a", "url": ""},
            "assets": {},
            "scenes": [{"id": "intro", "tag": "導入", "speaker": "zundamon", "dialogue": "d", "body_tex": "x"}],
            "segments": {"preview_until_scene_id": "intro"},
        }
    )
    updated = build_script_for_qa_overview_questions_hints(base_script=base, question_set=qs, answer_set=ans)
    assert updated.segments.preview_until_scene_id is not None
    assert updated.segments.preview_until_scene_id.endswith("_hint")
    assert any(k.startswith("qa_q1_ev1") for k in updated.assets.keys())
    assert any(s.id == "qa_overview" for s in updated.scenes)

