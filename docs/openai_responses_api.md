# OpenAI Responses API 利用メモ（本プロジェクト用）

このドキュメントは「何度もAPIを調べ直さない」ために、**本リポジトリでの Responses API の使い方**だけを最小限まとめたもの。

前提:
- 本プロジェクトは `store=false` を常に付ける（OpenAI側に保存しない）
- 数式が多い論文は **ページ画像をそのまま入力**する（テキスト抽出を避ける）
- Structured Outputs を使い、Pydanticモデルに準拠した出力を要求する（SDKの `responses.parse`）
- デバッグ用と本番用でモデルを切り替えられるようにする（環境変数で制御）

参照（公式）:
```text
https://platform.openai.com/docs/api-reference/responses/create
https://platform.openai.com/docs/guides/structured-outputs?api-mode=responses
```

## 1. よくある落とし穴

### `response_format` は Responses API では使わない

過去のパラメータ `response_format` は Responses API ではエラーになる。
Structured Outputs は **`text.format`** に移動している。

エラー例（実際に出たもの）:
```json
{
  "error": {
    "message": "Unsupported parameter: 'response_format'. In the Responses API, this parameter has moved to 'text.format'."
  }
}
```

### Structured Outputs の JSON Schema 制約に注意

Structured Outputs（`text.format.type = json_schema`）は **JSON Schema を厳格に要求**する。
本プロジェクトでは特に次を満たすよう正規化して送る（実装で吸収する）。

- `type: object` のスキーマには `additionalProperties: false` が必要（少なくともルート）
- `required` は `properties` の全キーを含む必要がある（「省略可能」は `null` を入れて表現する）

## 2. リクエスト形（このプロジェクトの最小形）

### 2.1 JSON（擬似コード）

```json
{
  "model": "gpt-4.1-mini",
  "store": false,
  "input": [
    {
      "role": "user",
      "content": [
        {"type": "input_text", "text": "instructions ..."},
        {"type": "input_text", "text": "Page 1:"},
        {"type": "input_image", "image_url": "data:image/png;base64,..." }
      ]
    }
  ],
  "text": {
    "format": {
      "type": "json_schema",
      "name": "output",
      "schema": {"type": "object", "...": "..."},
      "strict": true
    }
  }
}
```

### 2.2 実装箇所

- Responses API クライアント: `app/integrations/llm_client.py`
  - `store: False` を固定
  - Structured Outputs は SDK の `client.responses.parse(..., text_format=<PydanticModel>)` を使用
- 画像入力（data URL）: `app/qa/strategies/a_single_pass_images.py`
  - `{"type": "input_image", "image_url": "data:..."}`

## 3. 出力の取り出し（最低限）

本プロジェクトは SDK 依存を避けるため、`output[*].content[*]` の `output_text` を拾って JSON として parse する。

実装:
- `app/integrations/llm_client.py`

## 4. モデル選択（本プロジェクト）

Q&A自動生成の「モデル切替」は Web UI のフォームから行う。

- debug: `OPENAI_MODEL_DEBUG`（未設定なら `gpt-5-mini`）
- main: `OPENAI_MODEL_MAIN`（未設定なら `OPENAI_MODEL`、さらに未設定ならコード側デフォルト）
