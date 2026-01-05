from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..core.config import Settings
from ..rendering.pdf_assets import crop_pdf_bbox_to_png, render_pdf_page


class RenderPdfPageArgs(BaseModel):
    pdf_path: str
    page: int = Field(ge=1)
    dpi: int = Field(default=200, ge=72, le=600)
    out_path: str


class CropPdfBboxArgs(BaseModel):
    pdf_path: str
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float] = Field(description="[x0,y0,x1,y1] ratios (0..1), origin top-left")
    dpi: int = Field(default=200, ge=72, le=600)
    out_path: str


class PurgeCacheArgs(BaseModel):
    mode: Literal["pdf", "pages", "all"]


class ToolResult(BaseModel):
    ok: bool = True
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


def get_tool_specs() -> list[dict[str, Any]]:
    """
    OpenAI-style tool specs (function calling) for local execution.
    This does not call any LLM; it only defines schemas and provides a dispatcher.
    """
    return [
        {
            "type": "function",
            "function": {
                "name": "render_pdf_page",
                "description": "Render a PDF page to a PNG image.",
                "parameters": RenderPdfPageArgs.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "crop_pdf_bbox",
                "description": "Crop a ratio bbox from a PDF page into a PNG image.",
                "parameters": CropPdfBboxArgs.model_json_schema(),
            },
        },
        {
            "type": "function",
            "function": {
                "name": "purge_cache",
                "description": "Purge cache directories under CACHE_DIR.",
                "parameters": PurgeCacheArgs.model_json_schema(),
            },
        },
    ]


def dispatch_tool_call(
    name: str,
    arguments: str | dict[str, Any],
    *,
    settings: Settings,
) -> ToolResult:
    """
    Execute a tool-call locally.
    `arguments` is either a JSON string (as returned by LLM tool calls) or a dict.
    """
    if isinstance(arguments, str):
        args_obj: dict[str, Any] = json.loads(arguments) if arguments else {}
    else:
        args_obj = arguments

    if name == "render_pdf_page":
        render_args = RenderPdfPageArgs.model_validate(args_obj)
        img = render_pdf_page(pdf_path=Path(render_args.pdf_path), page=render_args.page, dpi=render_args.dpi)
        out = Path(render_args.out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        return ToolResult(message="rendered", data={"out_path": str(out)})

    if name == "crop_pdf_bbox":
        crop_args = CropPdfBboxArgs.model_validate(args_obj)
        out = Path(crop_args.out_path)
        crop_pdf_bbox_to_png(
            pdf_path=Path(crop_args.pdf_path),
            page=crop_args.page,
            bbox=crop_args.bbox,
            out_path=out,
            dpi=crop_args.dpi,
        )
        return ToolResult(message="cropped", data={"out_path": str(out)})

    if name == "purge_cache":
        purge_args = PurgeCacheArgs.model_validate(args_obj)
        cache_root = Path(settings.cache_dir)
        if purge_args.mode == "all":
            if cache_root.exists():
                shutil.rmtree(cache_root)
            return ToolResult(message="purged all cache", data={"cache_dir": str(cache_root)})
        if purge_args.mode == "pdf":
            downloads = cache_root / "downloads"
            if downloads.exists():
                shutil.rmtree(downloads)
            return ToolResult(message="purged pdf download cache", data={"path": str(downloads)})
        if purge_args.mode == "pages":
            pages_dir = cache_root / "pages"
            if pages_dir.exists():
                shutil.rmtree(pages_dir)
            return ToolResult(message="purged pages cache", data={"path": str(pages_dir)})

    raise ValueError(f"Unknown tool: {name}")
