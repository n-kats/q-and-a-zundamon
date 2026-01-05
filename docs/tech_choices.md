# 技術選定（MVP）

## 言語/基盤
- 言語: Python
- Web/API: FastAPI
- 設定/スキーマ: Pydantic（台本JSON・メタJSONの検証）

## GUI（ブラウザ）
- 方針: FastAPIのサーバレンダ + HTMX（MVP最短）
  - 理由: 画面数が少なく「入力→進捗→プレビュー→編集→再レンダ」を素早く作れる
  - 将来: 必要になったらReact等に置き換え可能（APIは維持）

## ストレージ/構成
- 方針: `_data/prod/storage/<session_id>/...` のファイル（JSON+生成物）を正とする
- インデックス: MVPは不要（必要になったらSQLiteを追加）
- キャッシュ: `cache/pdf`, `cache/pages`（プリセット削除対象にしやすくする）

## PDF/URL → ページ画像化
- 方針: `pdf2image`（Poppler）でPDF→画像（PyMuPDFはAGPLのため不採用）
  - 理由: 枯れていて画質が安定し、ページ画像化の事例が多い
  - 注意: DockerにPoppler（`pdftoppm`/`pdftocairo`）依存が入る
- URL取得: `httpx`（arXiv等はPDF URLに正規化する想定）
  - MCPサーバーは使わず、LLMのtool-call（関数呼び出し）として扱えるローカルツールとして実装し、キャッシュ管理と統合する

## 図表/数式のBBox
- 方針: BBoxはメタ（座標）として保存。画像保存は必須にしない。
- 自動推定: VLM（外部API/内部モデルどちらでも差し替え可能にする）
- 失敗時: 最終動画作成時にGUIで手修正（ページ選択+矩形編集）

## 字幕/テロップ（引用常時表示）
- 方針: 字幕・セリフ・引用テロップはTeX（LuaLaTeX。現状は `article` + `geometry`）側でレイアウトする（ASSは使わない）
  - 理由: 表現力（数式/TikZ含む）を制限しないため、レンダ基盤をTeXに寄せる
  - 引用: 常時表示（タイトル/著者/URL）。URL短縮規則は別途決定。

## 音声（VOICEVOX）
- 方針: VOICEVOX EngineをDockerでHTTP起動し、FastAPI/CLIから叩く
- 話者: ずんだもん（基本）/めたん（AI模範）/つむぎ（投稿者模範）
- 読み変換:
  - ルール+辞書（プロジェクト共通、GUIで追加）
  - 英語/記号読みは辞書優先、足りない分は「候補生成」で補助（LLM呼び出し=revision増）

## レンダリング
- 方針: TeX（LuaLaTeX）でスライドPDF生成 → ページ画像化 → ffmpegで動画化・音声合成
- 出力: `preview.mp4`（模範解答前まで）と`final.mp4`、`thumbnail.png`

## 数式・図（TikZ等）の表現
- 方針: 表現力を制限しないため、以下の二段構え
  - 通常の数式: LuaLaTeX上でTeX数式として組版
  - TikZ/特殊LaTeX: TeXLiveでそのまま組版（必要なら外部化で高速化）
- Docker: TeXLive導入を許容（サイズ増は許容）
- フォールバック: どうしても生成できない場合は論文ページの式/図をBBox引用で表示

## ジョブ実行（長時間処理）
- 方針: MVPは「単一ワーカー（逐次）」で良い
  - APIはジョブ開始/進捗/成果物参照のみ
  - 実体はCLI（またはワーカープロセス）が `session_id` を処理してファイルに書く
  - 将来: 並列化が必要になったらキュー（Redis/RQ等）を導入

## 外部LLM/VLM
- 方針: Providerを抽象化して差し替え可能にする（OpenAI/他）
- revision規則: LLM/VLM呼び出しが発生したら`revision`を上げる（部分再生成でも同様）
