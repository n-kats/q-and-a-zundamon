# 台本スキーマ案（JSON → TeX）

目的: JSONで「タイムライン/話者/素材参照」を持ち、PythonでTeX（LuaLaTeX）用の`.tex`を生成する。レイアウトの自由度を落とさないため、各シーンのメイン表示はTeX本文で表現し、画像等の素材は`assets`で宣言してTeXから参照する。

補足（現状実装）:
- 現在は Beamer ではなく `article` + `geometry` で「1ページ=1スライド」を実現している（`app/templates/tex/slides.tex.j2`）。

## 1. 全体構造（案）
- `meta`: 生成・再現性用（session/revision、モデル、設定など）
- `paper`: 引用常時表示（タイトル/著者/URL）
- `assets`: 素材宣言（PDF切り抜き、外部画像、TikZ生成物など）
- `scenes[]`: シーン列（基本は1発話=1シーン）
- `segments`: preview/final等の区切り（模範解答開始点など）

## 2. `assets`（素材宣言）
TeX側ではキー（参照名）で扱い、実体（切り抜き画像生成等）はPython側が解決してファイルとして配置する。

例:
```json
{
  "assets": {
    "fig2": { "type": "pdf_crop", "source": {"kind": "url", "url": "..."}, "page": 3, "bbox": [0.10,0.20,0.90,0.78], "label": "Figure", "number": "2" },
    "eq3":  { "type": "pdf_crop", "source": {"kind": "upload", "file": "paper.pdf"}, "page": 5, "bbox": [0.12,0.28,0.88,0.58], "label": "Equation", "number": "3" },
    "logo": { "type": "image", "path": "static/logo.png" },
    "tikz1": { "type": "tex_render", "engine": "lualatex", "tex": "\\begin{tikzpicture}...\\end{tikzpicture}" }
  }
}
```

### 2.1 `type`の候補（MVP）
- `pdf_crop`: PDFページ画像からBBox切り抜き（BBoxはメタ情報として保存）
- `image`: 既存画像ファイルをそのまま利用

（拡張）
- `tex_render`: TeXからSVG/PNG生成（TikZ等）

## 3. `scenes[]`（シーン）
各シーンはTeX本文（=スライドの中身）を直接持てるようにする。

例:
```json
{
  "id": "s02",
  "tag": "概要",
  "speaker": "zundamon",
  "dialogue": "まずは手法の全体像を見るのだ。",
  "timing": { "pre_ms": 200, "post_ms": 300 },
  "body_tex": "\\MainArea{\\Asset{fig2}}"
}
```

### 3.0 `tag`（任意）
編集・挿入位置の指定に使うため、シーンに任意のタグを付与できる。

- 候補（MVP）: `導入` / `概要` / `出題` / `考慮時間` / `模範解答` / `閉め`

### 3.1 TeX側の想定マクロ
Pythonが生成するTeXテンプレに、最低限次のマクロを用意しておくと扱いやすい。

- `\\HeaderCitation{<title>}{<authors>}{<url>}`: 引用常時表示（上部帯）
- `\\Character{<speaker>}`: 立ち絵/名前ラベル（話者で切替）
- `\\Dialogue{<text>}`: セリフ枠（文字数/改行ルールはここに寄せる）
- `\\MainArea{<content>}`: メイン表示領域（図表/数式/カード等）
- `\\Asset{<name>}`: `assets`の参照（Pythonが`<name>`→ファイルパスへ解決）

この設計にすると「mainをJSON構造で固定」せず、表現力はTeXに委ねつつ、素材の生成・管理だけをJSONで統一できる。

## 4. `dialogue`の扱い
- 基本: `dialogue`はプレーンテキスト（PythonでTeXエスケープして`\\Dialogue{}`に入れる）
- 例外: ルビ等が必要なら`dialogue_tex`を追加してTeXを直接許可（危険なので用途を限定）

## 5. `segments`
例:
```json
{ "segments": { "preview_until_scene_id": "s20" } }
```
`preview.mp4`は指定シーンまでで生成する。

## 6. 未決事項（確定が必要）
- `assets.source`の扱い（URL/PDFアップロードの参照方法、キャッシュ方針）
- `pdf_crop`の座標系（確定）
  - `bbox`: ページ内の割合で指定する（解像度非依存）
  - 形式: `[x0, y0, x1, y1]`（左上原点、0〜1）
  - `x0<x1`、`y0<y1`
  - 回転ページ等の扱いはレンダ時に正規化してからBBoxを適用する
- `tex_render`の出力形式（PNG優先か、SVGも扱うか）
