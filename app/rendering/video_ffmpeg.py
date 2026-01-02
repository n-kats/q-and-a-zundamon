from __future__ import annotations

from pathlib import Path
import subprocess


def _run_ffmpeg(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = "\n".join(
            [
                f"ffmpeg failed (exit={proc.returncode})",
                "cmd: " + " ".join(cmd),
                "stdout:\n" + (proc.stdout or "").strip(),
                "stderr:\n" + (proc.stderr or "").strip(),
            ]
        ).strip()
        raise RuntimeError(msg)


def ffmpeg_image_audio_to_mp4(
    image_path: Path, audio_path: Path, out_path: Path, fps: int = 30
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-i",
        str(image_path),
        "-i",
        str(audio_path),
        # Ensure dimensions are even for yuv420p/libx264.
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v",
        "libx264",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-shortest",
        str(out_path),
    ]
    _run_ffmpeg(cmd)


def ffmpeg_concat_mp4(segments: list[Path], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not segments:
        raise ValueError("no segments to concat")
    concat_list = out_path.parent / "concat.txt"
    concat_list.write_text(
        "\n".join([f"file '{p.resolve().as_posix()}'" for p in segments]) + "\n",
        encoding="utf-8",
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(out_path),
    ]
    _run_ffmpeg(cmd)
