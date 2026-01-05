from __future__ import annotations

import io
import wave


def pad_wav_bytes(*, wav_bytes: bytes, pre_ms: int = 0, post_ms: int = 0) -> bytes:
    """
    Pad a PCM WAV with silence before/after.

    Preserves input WAV params (channels/sample_width/framerate).
    """
    pre_ms = int(pre_ms or 0)
    post_ms = int(post_ms or 0)
    if pre_ms <= 0 and post_ms <= 0:
        return wav_bytes

    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as rf:
            params = rf.getparams()
            frames = rf.readframes(rf.getnframes())
    except Exception:
        return wav_bytes

    framerate = int(params.framerate)
    channels = int(params.nchannels)
    sample_width = int(params.sampwidth)

    def _silence(ms: int) -> bytes:
        if ms <= 0:
            return b""
        n_frames = max(0, int(framerate * (ms / 1000.0)))
        return b"\x00" * (n_frames * channels * sample_width)

    out_frames = _silence(pre_ms) + frames + _silence(post_ms)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(framerate)
        wf.writeframes(out_frames)
    return buf.getvalue()

