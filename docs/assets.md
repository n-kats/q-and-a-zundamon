# アセット（素材）管理

実体ファイルは `_data/assets/` に置き、メタ情報（製作者/URL/注意点）は JSON で管理します。

## 実体ファイル

- 置き場所: `_data/assets/`
- コミットしない（`.gitignore` 対象）

## レジストリ JSON

- デフォルト: `configs/assets.json`（コミット対象）
- 形式（製作者ごと）:

```json
{
  "製作者名": [
    {
      "name": "asset_key",
      "path": "_data/assets/xxx.png",
      "url": "https://example.com",
      "license": "CC BY 4.0（例）",
      "note": "注意点（任意）",
      "generate_command": "python tools/psd_export.py export --in \"path/to/source.psd\" -c \"path/to/export_config.json\" --out \"_cache/assets_work/src.png\" && python tools/crop_asset.py --in \"_cache/assets_work/src.png\" --out \"_data/assets/xxx.png\""
    }
  ]
}
```

`name` は `\\Asset{...}` のキー（および `script.json` の `assets` のキー）として使います。
`license` にはライセンス表記（例: CC BY 4.0 / 配布元参照）を記録します。
`note` には注意点（例: 商用可否 / クレジット要否 / 禁止事項など）を記録します。
`generate_command` は書き出し手順のメモ（任意、未指定/`null`可）です。

## 使い方（台本/TeX）

スライド本文の TeX に `\\Asset{name}` を書くと、`assets/name.png` が貼られます。

クレジットは、レンダリング対象のシーン本文に出現した `\\Asset{...}` を抽出して、動画末尾に自動で追加します。

## 画像からの書き出し（作業用ツール）

画像を直接 `\\Asset{...}` で使うことはできないため、PNG（RGBA）に書き出して使います。

```bash
uv run python tools/crop_asset.py --in path/to/source.png --xmin 0 --ymin 0 --xmax 512 --ymax 512 --out _data/assets/xxx.png
```

- `--xmin/--ymin/--xmax/--ymax` はピクセル指定です（未指定ならGUIで選択）。

書き出し後に、同じ範囲を再現できる `generate_command`（座標・シェルエスケープ込み）を表示します。

### PSDのレイヤー一覧/指定書き出し

レイヤー一覧:

```bash
uv run python tools/psd_export.py --in path/to/source.psd --list-layers
```

指定レイヤーを書き出し（レイヤーパスは `--list-layers` の表示を参照）:

```bash
uv run python tools/psd_export.py --in path/to/source.psd --layer "Group/Layer" --out _data/assets/xxx.png
```

複数レイヤーを重ねて書き出し:

```bash
uv run python tools/psd_export.py --in path/to/source.psd --layer "A" --layer "B" --out _data/assets/xxx.png
```

- PSDの依存: `psd-tools`（未導入の場合は `uv add psd-tools`）

### PSD export の config/export ワークフロー

対話的にレイヤー選択をして、JSON（`visible_layers` のみ）を生成:

```bash
python tools/psd_export.py config --in path/to/source.psd --out export_config.json
```

既存の config を初期値として読み込み（JSON優先）:

```bash
python tools/psd_export.py config --in path/to/source.psd -c export_config.json --out export_config.json
```

config に従って選択レイヤーを重ねて書き出し:

```bash
python tools/psd_export.py export --in path/to/source.psd -c export_config.json --out _cache/assets_work/src.png
```

- `config` は常に対話式です（番号指定、`a`/`v`/`c`）。
- グループを選択すると配下のレイヤーをまとめて選べます。
- PSDのレイヤー構造が変わった場合（パス変更）は、export でエラーになるので `config` を作り直してください。
- export はPSDで「見えていない（実効的に非表示）」レイヤーは反映しません（まずPSD側で表示状態にしてください）。
