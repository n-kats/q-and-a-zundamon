from __future__ import annotations

from .models import Script


def _norm_scene_id(v: str | None) -> str | None:
    if v is None:
        return None
    s = v.strip()
    return s if s else None


def validate_script_for_render(script: Script) -> None:
    scene_ids = [s.id.strip() for s in script.scenes]
    if not scene_ids:
        raise ValueError("scenes が空です。")
    if any(not sid for sid in scene_ids):
        raise ValueError("scene id が空です。")
    if len(set(scene_ids)) != len(scene_ids):
        raise ValueError("scene id が重複しています。")

    preview_from = _norm_scene_id(script.segments.preview_from_scene_id)
    preview_until = _norm_scene_id(script.segments.preview_until_scene_id)
    final_from = _norm_scene_id(script.segments.final_from_scene_id)
    final_until = _norm_scene_id(script.segments.final_until_scene_id)

    for key, v in [
        ("preview_from_scene_id", preview_from),
        ("preview_until_scene_id", preview_until),
        ("final_from_scene_id", final_from),
        ("final_until_scene_id", final_until),
    ]:
        if v is not None and v not in scene_ids:
            raise ValueError(f"{key} が scenes に存在しません。")

    def _check_order(from_id: str | None, until_id: str | None, prefix: str) -> None:
        if from_id is None or until_id is None:
            return
        if scene_ids.index(from_id) > scene_ids.index(until_id):
            raise ValueError(f"{prefix} の範囲が不正です（from > until）。")

    _check_order(preview_from, preview_until, "preview")
    _check_order(final_from, final_until, "final")
