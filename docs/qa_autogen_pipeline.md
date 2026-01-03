# 自動Q&A生成→シーン生成→動画化（実装メモ）

目的: 「質問生成が終わったら、そのまま動画化まで進める」ための最小導線を、既存のレンダリング基盤（LuaLaTeX→PDF→画像→ffmpeg + VOICEVOX）に乗せる。

本ドキュメントは「今回の実装」の挙動・入出力・ファイル配置をまとめる。

## 1. 入口（GUI/HTTP）

セッション画面の「自動質問生成（A: 画像→3問）」フォームから実行する。

- エンドポイント: `POST /sessions/{session_id}/qa/autogen`
- 入力: PDF先頭 `max_pages` を画像化して OpenAI Responses API に渡す（数式系はOCRしない）
- 生成物:
  - `qa_autogen_questions.json`（3問固定）
  - `qa_autogen_answers.json`（overview + 3問のAI解答例）
  - （任意）`script.json`（「概要→出題→ヒント」シーンを自動生成）
  - （任意）`preview.mp4`（上記 `script.json` をレンダリング）

## 2. 生成フロー（A戦略）

### 2.1 質問（3問）

- 実装: `app/qa/strategies/a_single_pass_images.py`
- Structured Outputs:
  - スキーマ: `app/qa/models.py` の `QuestionSet`
  - 検証: `app/qa/validation.py` の `validate_question_set`
- 根拠:
  - 各質問に `evidence[]: {page, bbox, kind, note}` を必須
  - `bbox` はページ画像に対する比率（0..1, 左上原点）

### 2.2 AI模範回答 + 論文概要

- 実装: `app/qa/strategies/a_single_pass_images_answers.py`
- Structured Outputs:
  - スキーマ: `app/qa/models.py` の `AnswerSet`
    - `overview.summary_bullets`（3〜5）
    - `overview.keywords`（3〜8）
    - `answers[]`（question_idごとに3件）
  - 検証: `app/qa/validation.py` の `validate_answer_set`
- 使い方（現状）:
  - `overview` はシーン生成で使用する
  - `answers[]` は JSON として保存するが、動画シーンにはまだ埋め込んでいない（今後拡張）

## 3. シーン生成（概要→出題→ヒント）

質問生成が完了したら、同じ実行で「動画にするための `script.json`」も作る。

- 実装: `app/qa/video_script.py`
- 生成されるシーン（概略）:
  - `qa_overview`: 概要（AnswerSet.overview）
  - 各質問について:
    - `qa_{question_id}_q`: 出題スライド（質問 + expected_output + checklist + 根拠の切り抜き）
    - `qa_{question_id}_hint`: ヒントスライド（3段ヒント）
- 根拠画像:
  - 各質問の `evidence[0]` のみを採用し、`PdfCropAsset` として `assets` に追加する
  - asset名: `qa_{question_id}_ev1`
  - PDFはセッションのアップロード（`paper.pdf`）を参照（`source.kind="upload"`）

注意:
- `scene.id` が既存と衝突しうるため、`qa/video_script.py` 側でユニーク化している。

## 4. 動画化（レンダリング）

動画化は既存のレンダリング基盤に委譲する。

- 実装: `app/rendering/pipeline.py` の `render_session_revision`
- 処理:
  1) `script.json` を読む
  2) `assets` を生成（PDF切り抜きなど）
  3) LuaLaTeXでPDF化
  4) PDFページ→画像
  5) VOICEVOXでシーンごとに音声生成
  6) ffmpegで `preview.mp4` を連結生成

`qa/autogen` のオプションで「生成後に動画プレビューも自動生成」を有効にすると、同処理をバックグラウンドで起動する（runログ/成果物は通常の render と同じ形式）。

## 5. revision とファイル配置

`POST /qa/autogen` は、オプションに応じて保存先revisionが変わる。

- `generate_video` をON:
  - 新しいrevision（`next_revision_number`）を `out_rev` として作り、そこへ `script.json`/生成JSONを保存する
- `generate_video` をOFF:
  - 現在のrevision（`rev`）に `qa_autogen_questions.json`/`qa_autogen_answers.json` を保存する（`script.json` は更新しない）

保存先（例）:
- `sessions/<session_id>/revisions/<rev>/qa_autogen_questions.json`
- `sessions/<session_id>/revisions/<rev>/qa_autogen_answers.json`
- `sessions/<session_id>/revisions/<rev>/script.json`（generate_video=ON時）
- `sessions/<session_id>/renders/<run_id>.preview.mp4`（auto_render_preview=ON時）

ページ画像キャッシュ:
- `_cache/qa_pages/<session_id>/<out_rev>/page_XXX.png`

## 6. OpenAI Responses API 運用ルール（本プロジェクト）

- SDK: `openai`（Responses API / Structured Outputs）
- `store=false` を固定（OpenAI側に保存しない）
- `metadata` は送らない（必要なら外部計測へ）
- デバッグ用モデルは `gpt-5-mini` をデフォルトにし、GUIで `debug/main` を選ぶ

詳細・落とし穴のメモは `docs/openai_responses_api.md` を正とする。

## 7. 既知の制約（現状）

- `AnswerSet.answers[]` は保存のみで、動画シーン（模範解答スライド）には未反映
- `evidence` は各質問の先頭1件のみをスライドに埋め込む（複数根拠は今後）
- VOICEVOX/TeX/ffmpeg が無い環境では `auto_render_preview` は失敗する（runログにエラーが残る）

