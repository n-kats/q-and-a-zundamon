from __future__ import annotations

import shutil
from pathlib import Path
from collections.abc import Callable

from ..core.sessions import SessionPaths
from ..domain.models import PdfCropAsset, Scene, Script
from .pdf_assets import crop_pdf_bbox_to_png, render_pdf_page
from .tex_beamer import compile_lualatex, write_beamer_tex
from .video_ffmpeg import ffmpeg_concat_mp4, ffmpeg_image_audio_to_mp4
from .voicevox import resolve_speaker_id_with_base_url, synthesize_wav_with_base_url
from .fallback_assets import write_dummy_png, write_silence_wav


def load_script(script_path: Path) -> Script:
    return Script.model_validate_json(script_path.read_text(encoding="utf-8"))


def stage_assets_for_tex(revision_assets_dir: Path, build_assets_dir: Path) -> None:
    build_assets_dir.mkdir(parents=True, exist_ok=True)
    for p in build_assets_dir.glob("*.png"):
        p.unlink()
    if not revision_assets_dir.exists():
        return
    for src in revision_assets_dir.glob("*.png"):
        shutil.copy2(src, build_assets_dir / src.name)


async def render_session_revision(
    paths: SessionPaths,
    revision: int,
    *,
    preview: bool,
    cache_dir: str | Path,
    voicevox_url: str,
    out_path: Path | None = None,
    log: Callable[[str], None] | None = None,
) -> Path:
    rev_dir = paths.revision_dir(revision)
    script_path = rev_dir / "script.json"
    if log:
        log(f"load script: {script_path}")
    script = load_script(script_path)

    # Determine scenes to render
    scenes = script.scenes
    if preview and script.segments.preview_until_scene_id:
        stop_id = script.segments.preview_until_scene_id
        out: list[Scene] = []
        for s in scenes:
            out.append(s)
            if s.id == stop_id:
                break
        scenes = out

    assets_dir = rev_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    # Resolve PDF path for pdf_crop assets
    # For MVP we store uploaded pdf at: _cache/uploads/<session_id>/paper.pdf
    uploaded_pdf = Path(cache_dir) / "uploads" / paths.session_id / "paper.pdf"

    # Generate asset images
    if log:
        log(f"assets: {len(script.assets)}")
    for name, asset in script.assets.items():
        if isinstance(asset, PdfCropAsset):
            out_path = assets_dir / f"{name}.png"
            crop_pdf_bbox_to_png(
                pdf_path=uploaded_pdf,
                page=asset.page,
                bbox=asset.bbox,
                out_path=out_path,
            )

    # Write TeX and compile
    build_dir = rev_dir / "build"
    tex_path = build_dir / "slides.tex"
    stage_assets_for_tex(assets_dir, build_dir / "assets")
    script_for_render = script.model_copy(update={"scenes": scenes})
    if log:
        log(f"write tex: {tex_path}")
    write_beamer_tex(script_for_render, tex_path=tex_path)
    if log:
        log("compile lualatex")
    pdf_path = compile_lualatex(tex_path=tex_path, out_dir=build_dir)

    # Convert pdf pages to images (one per scene)
    # Use pdf2image via poppler through the same helper: render page from PDF as image.
    slide_images: list[Path] = []
    for i, scene in enumerate(scenes, start=1):
        if log:
            log(f"render slide image: scene={scene.id} page={i}")
        img = render_pdf_page(pdf_path=pdf_path, page=i, dpi=200)
        img_path = build_dir / f"slide_{i:04d}.png"
        img.save(img_path, format="PNG")
        slide_images.append(img_path)

    # Voice synthesis per scene
    audio_dir = rev_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    speaker_cache: dict[str, int] = {}
    segments: list[Path] = []
    for idx, scene in enumerate(scenes, start=1):
        if log:
            log(f"voice: scene={scene.id} speaker={scene.speaker}")
        speaker_key = scene.speaker
        speaker_id = speaker_cache.get(speaker_key)
        if speaker_id is None:
            speaker_id = await resolve_speaker_id_with_base_url(speaker_key, base_url=voicevox_url)
            speaker_cache[speaker_key] = speaker_id
        wav_path = audio_dir / f"{idx:04d}_{scene.id}.wav"
        try:
            wav_bytes = await synthesize_wav_with_base_url(scene.dialogue, speaker_id=speaker_id, base_url=voicevox_url)
            wav_path.write_bytes(wav_bytes)
        except Exception:
            write_silence_wav(wav_path, seconds=1.0)

        slide_path = slide_images[idx - 1]
        if not slide_path.exists():
            write_dummy_png(
                slide_path,
                text="\n".join(
                    [
                        "Missing slide image",
                        f"session_id: {paths.session_id}",
                        f"scene: {idx:04d}_{scene.id}",
                    ]
                ),
            )

        seg_path = build_dir / f"seg_{idx:04d}.mp4"
        if log:
            log(f"ffmpeg segment: {seg_path.name}")
        ffmpeg_image_audio_to_mp4(slide_path, wav_path, seg_path)
        segments.append(seg_path)

    if out_path is None:
        out_name = "preview.mp4" if preview else "final.mp4"
        out_path = paths.renders_dir / out_name
    if log:
        log(f"ffmpeg concat: {out_path}")
    ffmpeg_concat_mp4(segments, out_path)
    return out_path
