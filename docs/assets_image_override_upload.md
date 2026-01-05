# 挿入画像の差し替え（アップロード）: 実装プラン

目的: BBox編集（pdf_cropの座標修正）を作り込む前に、GUI上で「図の貼り替え」により復旧できる導線を用意する。
VLMのBBox推定が外れた時でも、投稿者が最短で「見た目が正しいスライド/動画」に戻せることを優先する。

---

## 背景と現状

- `script.json` の `assets` は `pdf_crop` / `image` を持てる（`app/domain/models.py`）。
- レンダリングでは `revisions/<rev>/assets/<name>.png` を生成し、TeXビルドに `assets/` としてステージして参照する（`app/rendering/pipeline.py`）。
- 現状、`pdf_crop` はレンダリング時に毎回切り抜きを生成し直すため、手動で `revisions/<rev>/assets/<name>.png` を置いても上書きされ得る。

このため「手動差し替え」を正式に扱うには、(A) 置き場を分ける、(B) 置き場は同じでも“上書きしない”規則を導入する、のどちらかが必要。

---

## 仕様（ユーザー視点）

### 何ができるようになるか
- 任意の `asset_name`（例: `qa_xxx_ev1`）に対して、PNG/JPG等をアップロードし、レンダリング時にその画像を優先して使う。
- 差し替えのON/OFF（元に戻す）をできる。
- どのシーンがそのアセットを参照しているかをUIで辿れる（最低限: 検索/一覧）。

### “BBox修正”との関係
- BBox修正は「同じPDFから切り抜きたい」時の最適解。
- 差し替えアップロードは「切り抜き自体を手で作る/別画像で置き換える」時の最短解。
- MVPでは差し替えを先行し、BBox修正UIは後から追加してもよい（差し替え導線はそのまま残る）。

---

## データ設計（保存場所と優先順位）

### 推奨案: “override専用ディレクトリ”方式
- 保存先:
  - `sessions/<session_id>/revisions/<rev>/assets_overrides/<asset_name>.png`
- 優先順位（レンダリング時）:
  1) `assets_overrides/<name>.png` があればそれを使用（pdf_crop/imageどちらでも上書き可能）
  2) なければ従来通り、`script.assets` から生成して `assets/<name>.png` を作る
  3) それも失敗したらダミーPNGで埋める（現状の挙動を踏襲）

理由:
- `pdf_crop` の“毎回生成”と競合せず、上書き事故を避けられる。
- 元画像（自動生成）と手動差し替えを同居させられる（比較/戻すが簡単）。

### 代替案（非推奨）: `assets/` へ直接上書き
- 実装は簡単だが、`pdf_crop` がレンダ時に再生成されると消えるため、優先度制御が必要になる。

---

## GUI/UX（MVP）

### 画面配置（どこで触れるか）
1) **シーン編集画面**（最優先）
   - `body_tex` の下に「このシーンで使っているアセット名」一覧（TeX本文から `\Asset{...}` 抽出、または `script.assets` を参照）。
   - 各アセットに「差し替え画像アップロード」「差し替え解除」ボタン。
2) **セッション画面**
   - “全アセット一覧”と検索（`asset_name` でフィルタ）。
   - どのrevisionに対して差し替えるか明示（既定: 画面で選択中のrev）。

### 操作フロー（最短）
1. セッション → シーン一覧 → シーン編集
2. `qa_xxx_ev1` などのアセット名を見つける
3. 画像をアップロード
4. スライドプレビュー/動画プレビューで反映確認

### 仕様の補助（ヘルプ表示）
- “アセット名とは何か / どこに書くか”のヘルプをUIに常設（折りたたみでOK）。
- 例:
  - `\Asset{qa_xxx_ev1}`（推奨マクロ）
  - 現状は `\includegraphics{assets/qa_xxx_ev1.png}` でも動くが、マクロを推奨する

---

## API設計（MVP）

### エンドポイント案
- `POST /sessions/{session_id}/assets/override/upload`
  - `rev`（必須）
  - `name`（必須: `asset_name`）
  - `file`（必須: 画像）
- `POST /sessions/{session_id}/assets/override/delete`
  - `rev`（必須）
  - `name`（必須）

### バリデーション/安全性
- `name` は `[A-Za-z0-9_\\-]+` のみ許可（パス traversal 防止）。
- アップロード画像はサイズ上限（例: 10MB）を設ける。
- 受け入れ形式は PNG/JPEG/WebP 等に限定し、最終的に PNG に正規化して保存する（透過が必要になりやすい）。
- 保存は必ず `sessions_dir` 配下の `assets_overrides/` に限定。

---

## レンダリング側の変更点（要件）

### 必須
- `assets_overrides/<name>.png` が存在する場合、それを TeX ビルド用 `assets/` に最優先で配置する。
- その場合、`pdf_crop` の再生成で上書きされない。

### 望ましい
- どのアセットが override されているかをUIで明示。
- override の有無がプレビュー生成（スライドサムネ/動画）に即反映される。

---

## テキスト挿入用マクロ（提案）

現状テンプレは `\includegraphics{assets/<name>.png}` 直書きでも動くが、UI/ヘルプと相性が良いので薄いマクロを追加する。

- `\Asset{<name>}`: `assets/<name>.png` を貼る
- `\AssetW{<name>}{<width>}`: 幅指定（例: `0.9\linewidth`）

※ どちらも「アセット名をキーにして探す」形にすることで、UIのコピーボタン/ヘルプ文言が安定する。

---

## 完了条件（Definition of Done）

- GUIから画像をアップロードすると、`assets_overrides/<name>.png` が作られ、次のプレビュー/レンダで反映される。
- 「差し替え解除」で元に戻る。
- `name` の入力/指定が不正な場合に安全に失敗し、ユーザーに理由を表示できる。
- どのrevisionに対する差し替えかがUIで明確。

