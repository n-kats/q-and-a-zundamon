from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class PageImage:
    page: int
    path: Path
    mime_type: str = "image/png"


def data_url_for_image(path: Path, *, mime_type: str) -> str:
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime_type};base64,{b64}"


def build_responses_input(
    *,
    instructions: str,
    pages: Iterable[PageImage],
    extra_text_blocks: list[str] | None = None,
) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"type": "input_text", "text": instructions}]
    for t in extra_text_blocks or []:
        tt = (t or "").strip()
        if tt:
            content.append({"type": "input_text", "text": tt})
    for p in pages:
        content.append({"type": "input_text", "text": f"Page {p.page}:"})
        # Responses API expects image_url as a string URL (data: URL is supported).
        content.append({"type": "input_image", "image_url": data_url_for_image(p.path, mime_type=p.mime_type)})
    return [{"role": "user", "content": content}]

