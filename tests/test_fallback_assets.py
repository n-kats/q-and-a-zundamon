from __future__ import annotations

from pathlib import Path
import wave

from PIL import Image

from app.rendering.fallback_assets import write_dummy_png, write_silence_wav


def test_write_dummy_png_creates_valid_png(tmp_path: Path) -> None:
    p = tmp_path / "dummy.png"
    write_dummy_png(p, text="hello")
    assert p.exists()
    img = Image.open(p)
    assert img.size[0] > 0 and img.size[1] > 0


def test_write_silence_wav_creates_valid_wav(tmp_path: Path) -> None:
    p = tmp_path / "silence.wav"
    write_silence_wav(p, seconds=0.1, sample_rate=24000)
    assert p.exists()
    with wave.open(str(p), "rb") as wf:
        assert wf.getframerate() == 24000
        assert wf.getnchannels() == 1
        assert wf.getnframes() > 0

