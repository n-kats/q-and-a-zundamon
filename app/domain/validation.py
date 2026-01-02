from __future__ import annotations

from .models import Script


def validate_script_for_render(script: Script) -> None:
    scene_ids = [s.id.strip() for s in script.scenes]
    if not scene_ids:
        raise ValueError("scenes が空です。")
    if any(not sid for sid in scene_ids):
        raise ValueError("scene id が空です。")
    if len(set(scene_ids)) != len(scene_ids):
        raise ValueError("scene id が重複しています。")

    preview_until = script.segments.preview_until_scene_id
    if preview_until is not None and preview_until.strip():
        if preview_until not in scene_ids:
            raise ValueError("preview_until_scene_id が scenes に存在しません。")
