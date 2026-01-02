from __future__ import annotations

import argparse
import json
import shlex
from pathlib import Path

from PIL import Image


def _coords_present(args: argparse.Namespace) -> tuple[bool, bool]:
    fields = [args.xmin, args.ymin, args.xmax, args.ymax]
    any_present = any(v is not None for v in fields)
    all_present = all(v is not None for v in fields)
    return any_present, all_present


def _validate_box(xmin: int, ymin: int, xmax: int, ymax: int, *, width: int, height: int) -> tuple[int, int, int, int]:
    if xmin < 0 or ymin < 0:
        raise ValueError("xmin/ymin must be >= 0")
    if xmax <= xmin or ymax <= ymin:
        raise ValueError("xmax/ymax must be greater than xmin/ymin")
    if xmax > width or ymax > height:
        raise ValueError(f"box out of bounds: box=({xmin},{ymin},{xmax},{ymax}) image={width}x{height}")
    return xmin, ymin, xmax, ymax


def _load_rgba(path: Path) -> Image.Image:
    if not path.exists():
        raise FileNotFoundError(path)

    if path.suffix.lower() == ".psd":
        raise RuntimeError("PSD is not supported by crop_asset.py. Export PNG first with tools/psd_export.py")

    with Image.open(path) as im:
        return im.convert("RGBA")


def export_crop_rgba(*, in_path: Path, box: tuple[int, int, int, int], out_path: Path) -> dict[str, int | str]:
    rgba = _load_rgba(in_path)
    xmin, ymin, xmax, ymax = _validate_box(*box, width=rgba.width, height=rgba.height)
    crop = rgba.crop((xmin, ymin, xmax, ymax))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out_path, format="PNG")
    return {"width": crop.width, "height": crop.height, "out_path": str(out_path)}


def _select_box_gui(img: Image.Image, *, title: str) -> tuple[int, int, int, int]:
    import tkinter as tk

    from PIL import ImageTk

    root = tk.Tk()
    root.title(title)

    max_w = 1200
    max_h = 800
    scale = min(1.0, max_w / img.width, max_h / img.height)
    disp_w = int(round(img.width * scale))
    disp_h = int(round(img.height * scale))
    disp = img if scale == 1.0 else img.resize((disp_w, disp_h), resample=Image.Resampling.LANCZOS)

    canvas = tk.Canvas(root, width=disp_w, height=disp_h, highlightthickness=1, highlightbackground="#d1d5db")
    canvas.pack(padx=12, pady=12)

    tk_img = ImageTk.PhotoImage(disp)
    canvas.create_image(0, 0, image=tk_img, anchor="nw")

    status = tk.StringVar(value="ドラッグで範囲指定 → Enter/Export で書き出し")
    label = tk.Label(root, textvariable=status, anchor="w", justify="left")
    label.pack(fill="x", padx=12, pady=(0, 12))

    box: dict[str, int] = {"xmin": 0, "ymin": 0, "xmax": 0, "ymax": 0}
    rect_id: int | None = None
    start: dict[str, int] = {"x": 0, "y": 0}

    def _clamp(v: int, lo: int, hi: int) -> int:
        return max(lo, min(hi, v))

    def _update_status() -> None:
        xmin = box["xmin"]
        ymin = box["ymin"]
        xmax = box["xmax"]
        ymax = box["ymax"]
        status.set(f"選択: xmin={xmin} ymin={ymin} xmax={xmax} ymax={ymax}  (画像: {img.width}x{img.height})")

    def on_down(event: tk.Event) -> None:
        nonlocal rect_id
        x = _clamp(int(event.x), 0, disp_w)
        y = _clamp(int(event.y), 0, disp_h)
        start["x"] = x
        start["y"] = y
        if rect_id is not None:
            canvas.delete(rect_id)
        rect_id = canvas.create_rectangle(x, y, x, y, outline="#ef4444", width=2)

    def on_drag(event: tk.Event) -> None:
        nonlocal rect_id
        if rect_id is None:
            return
        x = _clamp(int(event.x), 0, disp_w)
        y = _clamp(int(event.y), 0, disp_h)
        canvas.coords(rect_id, start["x"], start["y"], x, y)

    def on_up(event: tk.Event) -> None:
        nonlocal rect_id
        if rect_id is None:
            return
        x0, y0, x1, y1 = canvas.coords(rect_id)
        left = int(min(x0, x1))
        right = int(max(x0, x1))
        top = int(min(y0, y1))
        bottom = int(max(y0, y1))

        xmin = int(round(left / scale))
        ymin = int(round(top / scale))
        xmax = int(round(right / scale))
        ymax = int(round(bottom / scale))
        box.update({"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax})
        _update_status()

    canvas.bind("<ButtonPress-1>", on_down)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_up)

    out: dict[str, int] = {}

    def export_and_close() -> None:
        try:
            _validate_box(
                box["xmin"],
                box["ymin"],
                box["xmax"],
                box["ymax"],
                width=img.width,
                height=img.height,
            )
        except Exception as e:
            status.set(f"エラー: {e}")
            return
        out.update(box)
        root.destroy()

    btn = tk.Button(root, text="Export", command=export_and_close)
    btn.pack(padx=12, pady=(0, 12), anchor="e")
    root.bind("<Return>", lambda _e: export_and_close())

    root.mainloop()
    if not out:
        raise RuntimeError("selection canceled")
    return out["xmin"], out["ymin"], out["xmax"], out["ymax"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Crop an image and export as RGBA PNG.")
    parser.add_argument("--in", dest="in_path", required=True, help="Input image path (PNG/JPEG/...)")
    parser.add_argument("--out", dest="out_path", required=True, help="Output PNG path")
    parser.add_argument("--xmin", type=int, help="Crop xmin in pixels")
    parser.add_argument("--ymin", type=int, help="Crop ymin in pixels")
    parser.add_argument("--xmax", type=int, help="Crop xmax in pixels")
    parser.add_argument("--ymax", type=int, help="Crop ymax in pixels")
    parser.add_argument("--json", action="store_true", help="Print JSON result to stdout")
    args = parser.parse_args()

    any_present, all_present = _coords_present(args)
    if any_present and not all_present:
        raise SystemExit("xmin/ymin/xmax/ymax must be all provided, or none to use GUI selection.")

    in_path = Path(args.in_path)
    out_path = Path(args.out_path)

    if all_present:
        box = (args.xmin, args.ymin, args.xmax, args.ymax)
    else:
        rgba = _load_rgba(in_path)
        box = _select_box_gui(rgba, title=f"crop_asset: {in_path.name}")

    res = export_crop_rgba(in_path=in_path, box=box, out_path=out_path)

    generate_command = shlex.join(
        [
            "uv",
            "run",
            "python",
            "tools/crop_asset.py",
            "--in",
            str(in_path),
            "--xmin",
            str(box[0]),
            "--ymin",
            str(box[1]),
            "--xmax",
            str(box[2]),
            "--ymax",
            str(box[3]),
            "--out",
            str(out_path),
        ]
    )
    if args.json:
        print(
            json.dumps(
                {
                    **res,
                    "xmin": box[0],
                    "ymin": box[1],
                    "xmax": box[2],
                    "ymax": box[3],
                    "generate_command": generate_command,
                },
                ensure_ascii=False,
            )
        )
    else:
        print(res["out_path"])
        print(generate_command)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

