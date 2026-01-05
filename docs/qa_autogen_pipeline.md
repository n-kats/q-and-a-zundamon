# 自動Q&A生成→シーン生成→動画化（実装メモ）

目的: 「質問生成が終わったら、そのまま動画化まで進める」ための最小導線を、既存のレンダリング基盤（LuaLaTeX→PDF→画像→ffmpeg + VOICEVOX）に乗せる。

本ドキュメントは「今回の実装」の挙動・入出力・ファイル配置をまとめる。

## 1. 入口（GUI/HTTP）

セッション画面の「自動質問生成（A: 画像→3問）」フォームから実行する。

- エンドポイント: `POST /sessions/{session_id}/qa/autogen`
- 送信方式: 既定はAJAX（画面遷移しない）。エラーはその場に表示する。
- 入力: PDF先頭 `max_pages` を画像化して OpenAI Responses API に渡す（数式系はOCRしない）
- 生成物:
  - `qa_autogen_questions.json`（3問固定）
  - `qa_autogen_answers.json`（overview + 3問のAI解答例、失敗時は未生成）
  - `qa_autogen_usage.json`（Responses API usageの記録）
  - `qa_autogen_costs.json`（usage + 単価 + USDJPY から算出した推論コスト推定）
  - （任意）`script.json`（「概要→出題→ヒント（+ 任意で模範解答）」シーンを自動生成）
  - （任意）出題動画（`preview_until_scene_id` までのレンダリング。run成果物として `runs/<run_id>.mp4`）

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
    - `overview.deep_dive_slides`（考慮時間ブロック用。8枚想定）
    - `answers[]`（question_idごとに3件）
  - 検証: `app/qa/validation.py` の `validate_answer_set`
- 使い方（現状）:
  - `overview` はシーン生成で使用する
  - `answers[]` は動画シーン（模範解答ブロック）に埋め込む

## 3. シーン生成（概要→出題→ヒント）

質問生成が完了したら、同じ実行で「動画にするための `script.json`」も作る。

- 実装: `app/qa/video_script.py`
- 生成されるシーン（概略）:
  - 導入:
    - `intro`: タイトル + 最重要図（1枚）
  - 概要:
    - `overview_1..n`: 概要ナレーション（最重要図を表示）
  - 出題:
    - `qa_{question_id}_ask_1..n`: 出題スライド（問題文。60字制約で自動分割。表示はテキストのみ）
    - `qa_{question_id}_react`: 一言リアクション（任意）
  - 考慮時間（= ヒント/論文詳細解説）:
    - `deep_dive_{i}_{k}`: 解説カード（論文切り抜き）+ ナレーション（同一表示のまま複数シーンに分割）
    - deep_dive が無い場合は、各問の `hints[]` を **1ヒント=1シーン**（`qa_{question_id}_hint_{n}`）として生成する
  - 模範解答:
    - `qa_{question_id}_ai`: AI回答例（めたん）
    - `qa_{question_id}_author`: 投稿者回答（つむぎ、後で編集）
    - `qa_{question_id}_compare`: 比較コメント（ずんだもん）
- 根拠画像:
  - 出題/模範解答: 各質問の `evidence[0]` を `PdfCropAsset` として `assets` に追加する
  - asset名: `qa_{question_id}_ev1`
  - 考慮時間: `overview.deep_dive_slides[].evidence` を `PdfCropAsset` として `assets` に追加する
    - asset名: `qa_deep_dive_{i}_ev{j}`
  - PDFはセッションのアップロード（`paper.pdf`）を参照（`source.kind="upload"`）

注意:
- `scene.id` が既存と衝突しうるため、`qa/video_script.py` 側でユニーク化している。
- `qa_autogen_answers.json` が無い（解答生成が未実行/失敗）場合でも、質問＋ヒントまでの台本は作れる。
  - この場合は `build_script_for_qa_questions_hints()` を使い、概要/模範解答はプレースホルダになる。
- 間（ポーズ）や右サイドバー表示は `app/qa/video_script.py` の `QaScriptTuning` と、Sceneのサイドバー用フィールドで調整する。
  - 質問→ヒントの間（既定: 20秒）
  - ヒントとヒントの間（既定: 数秒）
  - 右サイドバーは「忘れ防止」目的で **出題済みの簡易問題リスト** を段階表示する:
    - 導入/概要: 空欄（枠だけ）
    - 出題: 空欄 → 1のみ → 1,2 → 1,2,3 と増える（以後も消えない）
    - 簡易表示は `QuestionItem.question_short`（質問生成と同時にLLMが生成）を用いる
      - `question_short` は非空・改行なし・短め（UIに収まる）を前提に検証する

## 4. 動画化（レンダリング）

動画化は既存のレンダリング基盤に委譲する。

- 実装: `app/rendering/pipeline.py` の `render_session_revision`
- 処理:
  1) `script.json` を読む
  2) `assets` を生成（PDF切り抜きなど）
  3) LuaLaTeXでPDF化
  4) PDFページ→画像
  5) VOICEVOXでシーンごとに音声生成
    - `scene.timing.pre_ms/post_ms` を使って、WAVへ無音を前後付与する（「間」を音声側で確実に反映するため）
  6) ffmpegで `.mp4` を連結生成（run成果物）

動画の種類:
- **出題動画（ヒントまで）**: `preview=true`（`segments.preview_until_scene_id` まで）
  - `qa/autogen` の「生成後に動画プレビューも自動生成」をONにすると、バックグラウンドでこの動画を作る。
- **全体動画**: `preview=false`（`segments.final_*` の範囲）
  - セッション画面の「動画生成」ボタンで作る（バックグラウンド実行）。

補足:
- レンダリングは `POST /sessions/{session_id}/render` でrunを作成し、バックグラウンドで実行する（ページ遷移は303のみ）。

## 5. revision とファイル配置

`POST /qa/autogen` は、オプションに応じて保存先revisionが変わる。

- 自動質問生成の実行（LLM/VLM呼び出し）を単位として、**常に新しいrevision（`next_revision_number`）を作る**。
  - `qa_autogen_questions.json` / `qa_autogen_answers.json` / `qa_autogen_usage.json` / `qa_autogen_costs.json` はこの `out_rev` に保存する
  - `qa_autogen_meta.json` は `requested_rev` / `base_rev` を記録する
- `generate_video` の扱い:
  - ON: `script.json` を「概要→出題→ヒント（+任意で模範解答）」の自動生成シーンに更新して `out_rev` に保存する
  - OFF: `script.json` はベース（base revision）のスナップショットとして `out_rev` に保存する（QAシーンは生成しない）
- `auto_render_preview` は `generate_video=ON` の場合のみ意味がある（台本が無いとプレビュー動画を作れないため）。

重要:
- 生成が失敗した場合に「壊れたrevisionディレクトリだけが増える」ことを避けるため、`generate_video=ON` 時は **生成・検証が完了してから** revision を作る。

保存先（例）:
- `sessions/<session_id>/revisions/<rev>/qa_autogen_questions.json`
- `sessions/<session_id>/revisions/<rev>/qa_autogen_answers.json`
- `sessions/<session_id>/revisions/<rev>/script.json`
- `sessions/<session_id>/renders/<run_id>.mp4`
- `sessions/<session_id>/meta/runs/<run_id>.json` / `.log`

ページ画像キャッシュ:
- `_cache/qa_pages/<session_id>/<base_rev>/page_XXX.png`（入力PDF→ページ画像のキャッシュ）

### 5.1 繰り返し実行時（動画が後ろに伸びる問題）と base revision

#### 症状
`/qa/autogen` を **自動生成済みの revision** に対して繰り返し実行すると、動画のシーン数が増え続けて「前回分が後ろに付く」ことがある。

#### 原因
`app/qa/video_script.py` のシーン生成は「生成したブロックの後ろに `base_script.scenes[1:]` を引き継ぐ」挙動を持つ。
そのため、**前回の自動生成revを base_script にすると**、前回生成したQAシーン群まで “残り” として末尾に引き継がれてしまう。

#### 対策（実装）
`/qa/autogen` は、requested rev が自動生成revだった場合でも **安定した base revision** を解決してから台本生成・レンダリングに使う。

- base revision の解決: `app/core/qa_autogen.py:resolve_qa_autogen_base_revision`
  - `qa_autogen_meta.json` があれば `base_rev` を優先
  - 無ければ `requested_rev` から遡って「`script.json` はあるが `qa_autogen_questions.json` が無い」revを base にする
- 出力revには `qa_autogen_meta.json` を保存する:
  - `requested_rev`: ユーザーが指定したrev
  - `base_rev`: 実際に台本生成のベースにしたrev
  - `generated_at`: JST ISO時刻

## 6. OpenAI Responses API 運用ルール（本プロジェクト）

- SDK: `openai`（Responses API / Structured Outputs）
- `store=false` を固定（OpenAI側に保存しない）
- `metadata` は送らない（必要なら外部計測へ）
- デバッグ用モデルは `gpt-5-mini` をデフォルトにし、GUIで `debug/main` を選ぶ
- タイムアウト（既定）: `OPENAI_TIMEOUT_S=300`（環境変数で変更可）

詳細・落とし穴のメモは `docs/openai_responses_api.md` を正とする。

## 7. 既知の制約（現状）

- `evidence` は各質問の先頭1件のみをスライドに埋め込む（複数根拠は今後）
- 解答生成が失敗した場合、出題動画は作れるが、模範解答ブロックはプレースホルダになる
- VOICEVOX/TeX/ffmpeg が無い環境では動画生成は失敗する（runログにエラーが残る）
