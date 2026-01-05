from __future__ import annotations

import shutil
from pathlib import Path
from collections.abc import Callable

from ..core.sessions import SessionPaths
from ..core.paper_pdf import ensure_paper_pdf_available
from ..core.assets_registry import find_asset_macro_names, load_assets_registry
from ..core.assets_registry import index_assets_registry_by_name
from ..core.speaker_faces import speaker_face_asset_name
from ..domain.models import ImageAsset, PdfCropAsset, Scene, Script
from .asset_credits import build_asset_credit_scenes
from .pdf_assets import crop_pdf_bbox_to_png, render_pdf_page
from .tex_slides import compile_lualatex, write_slides_tex
from .video_ffmpeg import ffmpeg_concat_mp4, ffmpeg_image_audio_to_mp4
from .voicevox import resolve_speaker_id_with_base_url, synthesize_wav_with_base_url
from .fallback_assets import write_dummy_png, write_silence_wav
from .wav_utils import pad_wav_bytes


def load_script(script_path: Path) -> Script:
    return Script.model_validate_json(script_path.read_text(encoding="utf-8"))


def _norm_scene_id(v: str | None) -> str | None:
    if v is None:
        return None
    s = v.strip()
    return s if s else None


def _slice_scenes(scenes: list[Scene], *, from_id: str | None, until_id: str | None) -> list[Scene]:
    if not scenes:
        return scenes
    scene_ids = [s.id for s in scenes]
    start = 0
    end = len(scenes) - 1
    if from_id is not None and from_id in scene_ids:
        start = scene_ids.index(from_id)
    if until_id is not None and until_id in scene_ids:
        end = scene_ids.index(until_id)
    if start > end:
        return []
    return scenes[start : end + 1]


def _filter_enabled_scenes(scenes: list[Scene]) -> list[Scene]:
    return [s for s in scenes if s.enabled]


def stage_assets_for_tex(revision_assets_dir: Path, build_assets_dir: Path) -> None:
    build_assets_dir.mkdir(parents=True, exist_ok=True)
    for p in build_assets_dir.glob("*.png"):
        p.unlink()
    if not revision_assets_dir.exists():
        return
    for src in revision_assets_dir.glob("*.png"):
        shutil.copy2(src, build_assets_dir / src.name)


def render_scene_preview_png(
    paths: SessionPaths,
    revision: int,
    *,
    script: Script,
    scene: Scene,
    cache_dir: str | Path,
    assets_store_dir: str | Path,
    assets_registry_path: str | Path,
    work_dir: Path,
    out_png_path: Path,
) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    out_png_path.parent.mkdir(parents=True, exist_ok=True)

    registry = load_assets_registry(assets_registry_path)
    registry_by_name = index_assets_registry_by_name(registry)

    updated_assets = dict(script.assets)
    needed_face_asset_names: set[str] = {speaker_face_asset_name(scene.speaker)}
    if scene.left_character is not None:
        needed_face_asset_names.add(speaker_face_asset_name(scene.left_character))
    if scene.right_character is not None:
        needed_face_asset_names.add(speaker_face_asset_name(scene.right_character))

    for name in sorted(needed_face_asset_names):
        if name not in registry_by_name:
            raise ValueError(f"missing face asset in assets registry: {name}")
        _, item = registry_by_name[name]
        updated_assets.setdefault(name, ImageAsset(type="image", path=item.path))

    script = script.model_copy(update={"assets": updated_assets})

    rev_dir = paths.revision_dir(revision)
    revision_assets_dir = rev_dir / "assets"
    revision_assets_dir.mkdir(parents=True, exist_ok=True)

    # Best-effort: prefer persistent upload PDF, else cached download, else legacy cache.
    # Draft previews should not try to download; missing PDFs will result in dummy assets.
    uploaded_pdf = (paths.meta_dir / "paper.pdf")
    if not uploaded_pdf.exists():
        uploaded_pdf = Path(cache_dir) / "downloads" / paths.session_id / "paper.pdf"
    if not uploaded_pdf.exists():
        uploaded_pdf = Path(cache_dir) / "uploads" / paths.session_id / "paper.pdf"

    for name, asset in script.assets.items():
        asset_png_path = revision_assets_dir / f"{name}.png"
        if asset_png_path.exists():
            continue
        if isinstance(asset, PdfCropAsset):
            try:
                crop_pdf_bbox_to_png(
                    pdf_path=uploaded_pdf,
                    page=asset.page,
                    bbox=asset.bbox,
                    out_path=asset_png_path,
                )
            except Exception as e:
                write_dummy_png(asset_png_path, text=f"PDF asset failed: {name}\n{e}")
        elif isinstance(asset, ImageAsset):
            assets_root = Path(assets_store_dir).resolve()
            src_path = Path(asset.path)
            if not src_path.is_absolute():
                src_path = (Path.cwd() / src_path).resolve()
            else:
                src_path = src_path.resolve()
            if assets_root not in src_path.parents and src_path != assets_root:
                raise ValueError(f"image asset path must be under {assets_root}: {src_path}")
            if src_path.exists():
                shutil.copy2(src_path, asset_png_path)
            else:
                write_dummy_png(asset_png_path, text=f"Missing asset: {name}\n{src_path}")

    tex_path = work_dir / "slides.tex"
    stage_assets_for_tex(revision_assets_dir, work_dir / "assets")
    script_for_render = script.model_copy(update={"scenes": [scene]})

    write_slides_tex(script_for_render, tex_path=tex_path)
    pdf_path = compile_lualatex(tex_path=tex_path, out_dir=work_dir)
    img = render_pdf_page(pdf_path=pdf_path, page=1, dpi=200)
    img.save(out_png_path, format="PNG")


async def render_session_revision(
    paths: SessionPaths,
    revision: int,
    *,
    preview: bool,
    cache_dir: str | Path,
    assets_store_dir: str | Path,
    assets_registry_path: str | Path,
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
    if preview:
        scenes = _slice_scenes(
            scenes,
            from_id=_norm_scene_id(script.segments.preview_from_scene_id),
            until_id=_norm_scene_id(script.segments.preview_until_scene_id),
        )
    else:
        scenes = _slice_scenes(
            scenes,
            from_id=_norm_scene_id(script.segments.final_from_scene_id),
            until_id=_norm_scene_id(script.segments.final_until_scene_id),
        )
    scenes = _filter_enabled_scenes(scenes)

    registry = load_assets_registry(assets_registry_path)
    registry_by_name = index_assets_registry_by_name(registry)
    updated_assets = dict(script.assets)
    needed_face_asset_names: set[str] = set()
    for scene in scenes:
        needed_face_asset_names.add(speaker_face_asset_name(scene.speaker))
        if scene.left_character is not None:
            needed_face_asset_names.add(speaker_face_asset_name(scene.left_character))
        if scene.right_character is not None:
            needed_face_asset_names.add(speaker_face_asset_name(scene.right_character))

    for name in sorted(needed_face_asset_names):
        if name not in registry_by_name:
            raise ValueError(f"missing face asset in assets registry: {name}")
        _, item = registry_by_name[name]
        updated_assets.setdefault(name, ImageAsset(type="image", path=item.path))
    script = script.model_copy(update={"assets": updated_assets})

    revision_assets_dir = rev_dir / "assets"
    revision_assets_dir.mkdir(parents=True, exist_ok=True)

    # Resolve PDF path for pdf_crop assets (download cache can be purged and re-downloaded).
    uploaded_pdf = await ensure_paper_pdf_available(paths=paths, cache_dir=cache_dir, script=script, timeout_s=30.0)

    # Generate asset images
    if log:
        log(f"assets: {len(script.assets)}")
    for name, asset in script.assets.items():
        if isinstance(asset, PdfCropAsset):
            asset_png_path = revision_assets_dir / f"{name}.png"
            crop_pdf_bbox_to_png(
                pdf_path=uploaded_pdf,
                page=asset.page,
                bbox=asset.bbox,
                out_path=asset_png_path,
            )
        elif isinstance(asset, ImageAsset):
            assets_root = Path(assets_store_dir).resolve()
            src_path = Path(asset.path)
            if not src_path.is_absolute():
                src_path = (Path.cwd() / src_path).resolve()
            else:
                src_path = src_path.resolve()
            asset_png_path = revision_assets_dir / f"{name}.png"
            if assets_root not in src_path.parents and src_path != assets_root:
                raise ValueError(f"image asset path must be under {assets_root}: {src_path}")
            if src_path.exists():
                shutil.copy2(src_path, asset_png_path)
            else:
                write_dummy_png(asset_png_path, text=f"Missing asset: {name}\n{src_path}")

    # Write TeX and compile
    build_dir = rev_dir / "build"
    tex_path = build_dir / "slides.tex"
    stage_assets_for_tex(revision_assets_dir, build_dir / "assets")
    script_for_render = script.model_copy(update={"scenes": scenes})

    # Append asset credits scenes (only for used \Asset{...} macros)
    used_assets: set[str] = set()
    for scene in script_for_render.scenes:
        used_assets |= find_asset_macro_names(scene.body_tex or "")
        used_assets.add(speaker_face_asset_name(scene.speaker))
        if scene.left_character is not None:
            used_assets.add(speaker_face_asset_name(scene.left_character))
        if scene.right_character is not None:
            used_assets.add(speaker_face_asset_name(scene.right_character))
    if used_assets:
        credits = build_asset_credit_scenes(used_asset_names=used_assets, registry=registry)
        if credits:
            script_for_render = script_for_render.model_copy(update={"scenes": [*script_for_render.scenes, *credits]})
    if log:
        log(f"write tex: {tex_path}")
    write_slides_tex(script_for_render, tex_path=tex_path)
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
            if (scene.dialogue or "").strip():
                wav_bytes = await synthesize_wav_with_base_url(scene.dialogue, speaker_id=speaker_id, base_url=voicevox_url)
                wav_bytes = pad_wav_bytes(
                    wav_bytes=wav_bytes,
                    pre_ms=scene.timing.pre_ms,
                    post_ms=scene.timing.post_ms,
                )
                wav_path.write_bytes(wav_bytes)
            else:
                seconds = max(1.0, (float(scene.timing.pre_ms + scene.timing.post_ms) / 1000.0))
                write_silence_wav(wav_path, seconds=seconds)
        except Exception:
            seconds = max(1.0, (float(scene.timing.pre_ms + scene.timing.post_ms) / 1000.0))
            write_silence_wav(wav_path, seconds=seconds)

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
