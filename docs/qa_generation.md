# 問題（3問）を作るアルゴリズム案（LLMの使い方）

方針（`docs/spec.md`）は維持したまま、**初見論文で受動視聴を避ける**ための「問題生成」を設計する。

ゴール:
- 「論文をだらだら説明する」ではなく、視聴者が**考えてアウトプットする**導線を作る
- “外部知識”に依存せず、**当該論文だけ**で答えられる問題に寄せる
- 生成物は **3問（記述式）** + **段階ヒント** + **模範解答のチェックリスト**

## 現状の前提（画像入力ベース）

数式が多い論文でテキスト抽出が壊れやすいため、入力は **PDFページ画像をOpenAI Responses APIの画像入力として直接渡す**のを基本とする。

このドキュメントは初期アイデアのメモであり、設計方針（戦略 + 共通基盤）は `docs/qa_strategy.md` を正とする。

## 5. 実装の最小骨格

- スキーマ（質問/解答/概要）: `app/qa/models.py`
- 質問セット検証: `app/qa/validation.py`（3問/難易度1..3/ヒント数/bbox範囲など）
- プロンプト生成: `app/qa/prompts.py`
- LLMクライアント（httpx）: `app/integrations/llm_client.py`
- A戦略（単発生成、画像入力）: `app/qa/strategies/a_single_pass_images.py`
- A戦略（解答例+概要、画像入力）: `app/qa/strategies/a_single_pass_images_answers.py`
- 自動生成結果→「概要→出題→ヒント」シーン化: `app/qa/video_script.py`

この構成にすると、実際の生成は「外部LLM」でも「別実装」でも差し替え可能。

## OpenAI Responses API メモ

Responses API のパラメータは変わりやすいので、本プロジェクトでの使い方は `docs/openai_responses_api.md` に集約する。

## 実装メモ（GUIまでの導線）

「自動質問生成→AI解答例生成→概要/出題/ヒントのシーン生成→動画プレビュー」の実装メモは `docs/qa_autogen_pipeline.md` を参照。
