# 論文Q&Aずんだもん（開発環境）

## 前提
- Docker / Docker Compose が使えること

## 環境変数（.env）
`.env.example` を `.env` にコピーして必要に応じて編集してください。

```bash
cp .env.example .env
```

## uvのインストール（ローカル）
Linuxの例:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
（`~/.local/bin`に入るので、必要ならPATHへ追加してください）

## 起動（本番相当）
```bash
docker compose up --build
```

権限（ホストのユーザーで実行）:
```bash
APP_UID="$(id -u)" APP_GID="$(id -g)" docker compose up --build
```

ログ（任意）:
- 既定では起動案内のみ日本語で表示し、アクセスログ（リクエストログ）は有効です。
- 変更する場合は `.env` で指定します:
```bash
APP_LOG_LEVEL=info
APP_ACCESS_LOG=0
```

開発（ホットリロード/ソースマウント）:
```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

VOICEVOX Engine をホストから直接叩きたい場合（デバッグ用途）:
```bash
docker compose -f docker-compose.yml -f docker-compose.voicevox-publish.yml up --build
```

起動確認:
- `http://localhost:8000/health`（ホスト側ポートは`.env`の`APP_PORT`で変更可）
- VOICEVOX疎通: `http://localhost:8000/health/voicevox`

GUI:
- `http://localhost:8000/`

## 主要サービス
- `app`: FastAPI（GUI/APIの母艦）
- `voicevox`: VOICEVOX Engine（音声合成）

補足:
- `voicevox` は `app` からコンテナ内ネットワーク (`http://voicevox:50021`) で接続するため、通常はホストへポート公開しません（必要なら `docker-compose.voicevox-publish.yml` を併用）。

## テスト（コンテナ）
```bash
docker compose -f docker-compose.test.yml run --rm test
```

## Python依存（uv）
Python依存は`uv`で管理します（`pyproject.toml`）。

Dockerでは起動時に`uv sync`を実行し、仮想環境は`_cache/venv`（`UV_PROJECT_ENVIRONMENT`）で運用します。
また、`uv`のダウンロード/ビルドキャッシュは`UV_CACHE_DIR`で`/workspace/_cache/uv`（例）に固定しておくと、`HOME`配下のキャッシュと混ざらず扱いやすいです。

ローカル（Docker外）で動かす場合の例:
```bash
uv add fastapi uvicorn httpx jinja2 pdf2image pillow pydantic python-multipart
uv sync --dev
APP_PORT=8000 APP_RELOAD=1 uv run python -m app.run
```

テスト:
```bash
uv run pytest
```

全チェック（テスト + 型 + lint/format）:
```bash
make all
```

依存一覧（`uv`環境）:
```bash
uv pip list
```

## Assets（素材）

- 実体: `_data/assets/`（コミットしない）
- メタ情報: `configs/assets.json`（コミット対象）で管理し、レンダリング時に `\Asset{...}` の使用分を動画末尾にクレジットとして自動追加します。
- 詳細: `docs/assets.md`

## ローカルツール（tool-call）
キャッシュ管理の都合でMCPサーバーは使わず、LLMのtool-call（関数呼び出し）として扱えるローカルツール（実体はPython関数）を用意します。

## PDF→画像化 / TeX
`app`コンテナには以下を同梱しています。
- `pdf2image`（Popplerの`pdftoppm/pdftocairo`を使用）
- `ffmpeg`
- TeXLive（LuaLaTeX/Beamer、TikZ、日本語）

## ドキュメント / 作業リスト
- 設計メモ・仕様: `docs/README.md`
- 実装TODO: `_worklist/README.md`
- 進捗（現状の成立範囲）: `_worklist/00-mvp-checklist.md`
