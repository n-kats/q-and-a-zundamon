from __future__ import annotations

from collections.abc import Sequence

from app.domain.models import Scene


def reorder_scenes_by_ids(*, scenes: Sequence[Scene], ordered_ids: Sequence[str]) -> list[Scene]:
    scene_map = {s.id: s for s in scenes}
    if len(scene_map) != len(scenes):
        raise ValueError("シーンIDが重複しています。")

    if len(ordered_ids) != len(scenes):
        raise ValueError("並び替えID数が不正です。")

    seen: set[str] = set()
    out: list[Scene] = []
    for scene_id in ordered_ids:
        if scene_id in seen:
            raise ValueError("並び替えIDが重複しています。")
        seen.add(scene_id)
        s = scene_map.get(scene_id)
        if s is None:
            raise ValueError(f"存在しないシーンIDです: {scene_id}")
        out.append(s)

    return out
