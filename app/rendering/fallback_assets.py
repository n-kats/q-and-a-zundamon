from __future__ import annotations

from pathlib import Path
import wave

from PIL import Image, ImageDraw, ImageFont


def write_dummy_png(path: Path, *, width: int = 1280, height: int = 720, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (width, height), color=(245, 245, 245))
    draw = ImageDraw.Draw(img)

    # Default bitmap font is always available; keep it simple.
    font = ImageFont.load_default()
    margin = 40
    draw.rectangle(
        [margin, margin, width - margin, height - margin],
        outline=(180, 180, 180),
        width=3,
    )
    draw.multiline_text(
        (margin + 20, margin + 20),
        text,
        fill=(20, 20, 20),
        font=font,
        spacing=6,
    )
    img.save(path, format="PNG")


def write_silence_wav(
    path: Path,
    *,
    seconds: float = 1.0,
    sample_rate: int = 24000,
    channels: int = 1,
    sample_width_bytes: int = 2,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(sample_rate * seconds))
    silence = b"\x00" * (n_frames * channels * sample_width_bytes)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width_bytes)
        wf.setframerate(sample_rate)
        wf.writeframes(silence)

