from __future__ import annotations

import pytest

from app.qa.models import Evidence, QuestionItem, QuestionSet
from app.qa.validation import validate_question_set


def test_validate_question_set_ok() -> None:
    qs = QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="この論文のキーワードAを自分の言葉で説明せよ？",
                question_short="キーワードAを説明せよ",
                reaction="キーワードの定義、押さえたいわね。",
                expected_output="one_sentence",
                hints=["概要ページを見る", "定義っぽい箇所を探す", "短く言い換える"],
                answer_checklist=["専門語を言い換えている", "論文の目的と矛盾しない"],
                evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.9, 0.25), kind="paragraph")],
            ),
            QuestionItem(
                id="q2",
                difficulty=2,
                question="手法の入力→処理→出力をフローチャートで描け？",
                question_short="手法の流れを図で描け",
                reaction="図にできると理解が一気に進むわよ。",
                expected_output="flow_diagram",
                hints=["全体図っぽいページを見る", "主要ブロックを3つに分ける", "入出力を矢印で結ぶ"],
                answer_checklist=["入力と出力が書けている", "主要ブロックが漏れていない"],
                evidence=[Evidence(page=2, bbox=(0.05, 0.2, 0.95, 0.8), kind="figure")],
            ),
            QuestionItem(
                id="q3",
                difficulty=3,
                question="主張Xを支える根拠（結果/式）と、その限界をセットで書け？",
                question_short="主張Xの根拠と限界を書け",
                reaction="ここ、論文の勝負どころね。",
                expected_output="claim_support_pairs",
                hints=["結果の表/図を探す", "差分が一番大きい指標を見る", "Limitationsも1つ添える"],
                answer_checklist=["主張が1つに絞れている", "根拠が具体（数値/式）である"],
                evidence=[Evidence(page=5, bbox=(0.1, 0.3, 0.9, 0.75), kind="table")],
            ),
        ]
    )
    validate_question_set(qs)


def test_validate_question_set_rejects_duplicate_difficulties() -> None:
    qs = QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="a？",
                question_short="a",
                reaction="w",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.1, 0.1, 0.2, 0.2))],
            ),
            QuestionItem(
                id="q2",
                difficulty=1,
                question="b？",
                question_short="b",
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
                question_short="c",
                reaction="w",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.3, 0.3, 0.4, 0.4))],
            ),
        ]
    )
    with pytest.raises(ValueError, match="difficulty 1/2/3"):
        validate_question_set(qs)


def test_validate_question_set_rejects_bad_bbox() -> None:
    qs = QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="a？",
                question_short="a",
                reaction="w",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.2, 0.2, 0.1, 0.3))],
            ),
            QuestionItem(
                id="q2",
                difficulty=2,
                question="b？",
                question_short="b",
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
                question_short="c",
                reaction="w",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.3, 0.3, 0.4, 0.4))],
            ),
        ]
    )
    with pytest.raises(ValueError, match="bbox must satisfy"):
        validate_question_set(qs)


def test_validate_question_set_rejects_missing_question_short() -> None:
    qs = QuestionSet(
        questions=[
            QuestionItem(
                id="q1",
                difficulty=1,
                question="a？",
                question_short="",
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
                question_short="b",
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
                question_short="c",
                reaction="w",
                expected_output="one_sentence",
                hints=["h1", "h2", "h3"],
                answer_checklist=["c1", "c2"],
                evidence=[Evidence(page=1, bbox=(0.3, 0.3, 0.4, 0.4))],
            ),
        ]
    )
    with pytest.raises(ValueError, match="question_short must be non-empty"):
        validate_question_set(qs)
