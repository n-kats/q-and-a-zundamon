# Repository Guidelines

## Project Structure & Module Organization
- `app/`: FastAPIアプリ本体。Beamer/LuaLaTeX→PDF→画像→ffmpegの動画生成と、tool-call用ローカルツールを含む。
  - `app/rendering/`: PDF/画像処理、TeX生成、VOICEVOX連携、ffmpeg連携。
  - `app/tools/`: tool-call（関数呼び出し）向けのスキーマ定義とディスパッチ。
- `app/templates/`: 最小GUIのJinja2テンプレート。
  - `app/templates/tex/`: LaTeX（Beamer）生成用のJinja2テンプレート。
- `tests/`: 単体テスト（純粋ロジック中心）。
- `docker/`: コンテナビルド（`docker/Dockerfile`）。
- `docs/`: 仕様・設計ノート。
- `_worklist/`: 実装TODO（マイルストーン別）。

生成物（コミットしない）: `_data/`, `_cache/`。

## Worklist Policy
- 新規機能/大きめの改善/実装計画を作成・追加する場合は、必ず `_worklist/` にTODOとして追記する（`docs/` に書く場合でも、対応する `_worklist/` の起票をセットにする）。

## Spec Consistency Policy
- 実装とドキュメントの内容が一致していない場合は、**どちらを正とするか必ず確認してから**修正する（独断で「実装が正」「ドキュメントが正」を決めない）。

## Build, Test, and Development Commands
`.env`作成:
```bash
cp .env.example .env
```
開発起動（FastAPI + VOICEVOX）:
```bash
docker compose up --build
```
ローカル依存（uv）:
```bash
uv sync --dev
uv run uvicorn app.web.app:app --reload
```
テスト:
```bash
uv run pytest
```

## Coding Style & Naming Conventions
- Python 3.12（`.python-version`）。インデントはスペース4。命名はPEP 8準拠を基本。
- 型ヒント（`dict[str, ...]`, `Path`）を優先し、責務が分かれる小さなモジュールに分割する。
- 依存は`pyproject.toml`で固定しない。追加は `uv add <pkg>` を使う。
- `session_id`: `YYYYMMDD-HHMMSS-XXXXXX`（JST時刻 + 6文字suffix）。ソートしやすいことを優先。

## Compatibility
- `app/` 配下の構造は随時見直し、互換性（旧importパス等）は原則維持しない。

## Testing Guidelines
- フレームワーク: `pytest`
- `tests/`配下に置き、外部プロセス/サービス（ffmpeg/TeX/VOICEVOX）を呼ばないテストを基本にする。
- 命名: `tests/test_*.py`、関数は`test_*`。

## Configuration & Security
- パスやサービスURLは`.env`で管理し、秘密情報はコミットしない。
- TeXは危険な入力になり得るため、ビルドで`shell-escape`は有効化しない（必要なら別途サンドボックス設計）。

## Dockerfile Guidelines
- `docker/Dockerfile` の変更は原則「末尾に追記」で行い、既存レイヤーのキャッシュを最大限活用する。
- 不要になった手順は削除せず、コメントで「将来消す」旨を残して無効化する（明示的に整理指示がある場合を除く）。
- Dockerfile全体の並べ替え/統合/削除などの整理は、明示的に指示があった場合のみ行う。
