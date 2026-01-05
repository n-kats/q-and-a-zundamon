from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.domain.models import Script
from app.qa.controls import GenerationBudget, GenerationControlsBundle
from app.qa.models import AnswerItem, AnswerSet, DeepDiveSlide, Evidence, PaperOverview, QuestionItem, QuestionSet
from app.qa.strategies.a_single_pass_images_answers import (
    ImageSinglePassAnswersParams,
    run_a_single_pass_images_answers,
)
from app.qa.strategies.images_input import PageImage
from app.qa.video_script import apply_author_answers_to_script, build_script_for_qa_overview_questions_hints


def _sample_qs() -> QuestionSet:
    return QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="a？",
                question_short="aの要点",
                reaction="なるほど。",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2), kind="paragraph", note=None)],
            ),
            QuestionItem(
                id="q2",
                difficulty=2,
                question="b？",
                question_short="bの要点",
                reaction="ちょっと難しそうね。",
                expected_output="bullets3",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=2, bbox=(0.2, 0.2, 0.3, 0.3), kind="figure", note=None)],
            ),
            QuestionItem(
                id="q3",
                difficulty=3,
                question="c？",
                question_short="cの要点",
                reaction="ここが本題ね。",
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
        operation: str | None = None,
    ) -> Any:
        self.calls.append({"input": input, "timeout_s": timeout_s, "model": model, "operation": operation})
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
    assert updated.segments.preview_until_scene_id.startswith("qa_q3_hint_")
    assert any(k.startswith("qa_q1_ev1") for k in updated.assets.keys())
    assert any(s.tag == "導入" for s in updated.scenes)
    assert any(s.tag == "概要" for s in updated.scenes)
    assert any(s.tag == "出題" for s in updated.scenes)
    assert any(s.tag == "模範解答" and s.speaker == "metan" for s in updated.scenes)
    assert any(s.tag == "閉め" for s in updated.scenes)


def test_build_script_for_qa_overview_questions_hints_sidebar_policy_blank_then_progressive_list() -> None:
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
            "scenes": [{"id": "closing", "tag": "閉め", "speaker": "zundamon", "dialogue": "d", "body_tex": ""}],
            "segments": {"preview_until_scene_id": "closing"},
        }
    )
    updated = build_script_for_qa_overview_questions_hints(base_script=base, question_set=qs, answer_set=ans)

    pre_ask = [s for s in updated.scenes if s.tag in {"導入", "概要"}]
    assert pre_ask
    assert all(s.sidebar_card_mode == "blank" for s in pre_ask)

    ask = [s for s in updated.scenes if s.tag == "出題"]
    assert ask
    assert all(s.sidebar_card_mode == "list" for s in ask)
    assert all((s.sidebar_question_index or 0) > 0 for s in ask)
    assert all(bool(s.sidebar_question_short) for s in ask)

    closing = [s for s in updated.scenes if s.tag == "閉め"]
    assert closing
    assert all(s.show_sidebar_card is True for s in closing)


def test_overview_uses_narration_lines_when_present() -> None:
    qs = _sample_qs()
    ans = AnswerSet(
        overview=PaperOverview(
            summary_bullets=["s1", "s2", "s3"],
            keywords=["k1", "k2", "k3"],
            narration_lines=["n1", "n2", "n3", "n4"],
        ),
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
            "scenes": [{"id": "whatever", "tag": "閉め", "speaker": "zundamon", "dialogue": "d", "body_tex": "x"}],
            "segments": {"preview_until_scene_id": "whatever"},
        }
    )
    updated = build_script_for_qa_overview_questions_hints(base_script=base, question_set=qs, answer_set=ans)
    overview_dialogues = [s.dialogue for s in updated.scenes if s.tag == "概要"]
    assert overview_dialogues[:4] == ["n1", "n2", "n3", "n4"]


def test_deep_dive_slides_generate_thinking_block_scenes_and_assets() -> None:
    qs = _sample_qs()
    deep_dive = []
    for i in range(8):
        deep_dive.append(
            DeepDiveSlide(
                title=f"解説{i+1}",
                topic="method",
                dialogue_lines=[f"l{i+1}-1", f"l{i+1}-2"],
                evidence=[Evidence(page=i + 1, bbox=(0.1, 0.1, 0.9, 0.9), kind="figure", note=None)],
            )
        )
    ans = AnswerSet(
        overview=PaperOverview(
            summary_bullets=["s1", "s2", "s3"],
            keywords=["k1", "k2", "k3"],
            deep_dive_slides=deep_dive,
        ),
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
            "scenes": [{"id": "closing", "tag": "閉め", "speaker": "zundamon", "dialogue": "d", "body_tex": ""}],
            "segments": {"preview_until_scene_id": "closing"},
        }
    )
    updated = build_script_for_qa_overview_questions_hints(base_script=base, question_set=qs, answer_set=ans)
    assert "qa_deep_dive_1_ev1" in updated.assets
    assert any(s.tag == "考慮時間" and s.id.startswith("deep_dive_") for s in updated.scenes)
    assert not any(s.tag == "考慮時間" and s.id.endswith("_hint") for s in updated.scenes)
    assert all(s.sidebar_card_mode == "list" for s in updated.scenes if s.tag == "考慮時間" and s.id.startswith("deep_dive_"))
    assert updated.segments.preview_until_scene_id is not None
    assert updated.segments.preview_until_scene_id.startswith("deep_dive_8_")


def test_apply_author_answers_to_script_updates_tsumugi_scenes() -> None:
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
            "scenes": [{"id": "closing", "tag": "閉め", "speaker": "zundamon", "dialogue": "d", "body_tex": ""}],
            "segments": {"preview_until_scene_id": "closing"},
        }
    )
    script = build_script_for_qa_overview_questions_hints(base_script=base, question_set=qs, answer_set=ans)
    updated = apply_author_answers_to_script(script=script, author_answers={"q2": "投稿者の回答2"})
    tsumugi_lines = [s.dialogue for s in updated.scenes if s.speaker == "tsumugi" and s.id.startswith("qa_q2_author")]
    assert tsumugi_lines
    assert any("投稿者の回答2" in d for d in tsumugi_lines)
