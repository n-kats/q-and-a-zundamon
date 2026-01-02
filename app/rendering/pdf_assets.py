from __future__ import annotations

from pathlib import Path

from pdf2image import convert_from_path
from PIL import Image


def clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def bbox_to_pixels(
    bbox: tuple[float, float, float, float], width: int, height: int
) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = (clamp01(v) for v in bbox)
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"Invalid bbox: {bbox}")
    left = int(round(x0 * width))
    top = int(round(y0 * height))
    right = int(round(x1 * width))
    bottom = int(round(y1 * height))
    return left, top, right, bottom


def render_pdf_page(
    pdf_path: Path,
    page: int,
    dpi: int,
) -> Image.Image:
    images = convert_from_path(
        str(pdf_path),
        dpi=dpi,
        first_page=page,
        last_page=page,
        fmt="png",
        thread_count=1,
    )
    if not images:
        raise ValueError(f"Failed to render page {page} from {pdf_path}")
    return images[0]


def crop_pdf_bbox_to_png(
    pdf_path: Path,
    page: int,
    bbox: tuple[float, float, float, float],
    out_path: Path,
    dpi: int = 200,
) -> None:
    page_img = render_pdf_page(pdf_path=pdf_path, page=page, dpi=dpi)
    left, top, right, bottom = bbox_to_pixels(bbox, page_img.width, page_img.height)
    crop = page_img.crop((left, top, right, bottom))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out_path, format="PNG")
