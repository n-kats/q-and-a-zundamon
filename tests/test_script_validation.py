from __future__ import annotations

import pytest

from app.domain.models import Script
from app.domain.validation import validate_script_for_render


def _script(payload: dict) -> Script:
    return Script.model_validate(payload)


def test_validate_script_ok() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [
                {"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""},
                {"id": "s2", "speaker": "metan", "dialogue": "d2", "body_tex": ""},
            ],
            "segments": {
                "preview_from_scene_id": "s1",
                "preview_until_scene_id": "s2",
                "final_from_scene_id": "s1",
                "final_until_scene_id": "s2",
            },
        }
    )
    validate_script_for_render(script)


def test_validate_script_rejects_duplicate_ids() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [
                {"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""},
                {"id": "s1", "speaker": "metan", "dialogue": "d2", "body_tex": ""},
            ],
            "segments": {"preview_until_scene_id": "s1"},
        }
    )
    with pytest.raises(ValueError, match="重複"):
        validate_script_for_render(script)


def test_validate_script_rejects_preview_until_missing() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [{"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""}],
            "segments": {"preview_until_scene_id": "missing"},
        }
    )
    with pytest.raises(ValueError, match="preview_until_scene_id"):
        validate_script_for_render(script)


def test_validate_script_rejects_preview_from_missing() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [{"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""}],
            "segments": {"preview_from_scene_id": "missing"},
        }
    )
    with pytest.raises(ValueError, match="preview_from_scene_id"):
        validate_script_for_render(script)


def test_validate_script_rejects_preview_range_inverted() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [
                {"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""},
                {"id": "s2", "speaker": "metan", "dialogue": "d2", "body_tex": ""},
            ],
            "segments": {"preview_from_scene_id": "s2", "preview_until_scene_id": "s1"},
        }
    )
    with pytest.raises(ValueError, match="preview"):
        validate_script_for_render(script)


def test_validate_script_rejects_final_range_inverted() -> None:
    script = _script(
        {
            "paper": {"title": "t", "authors": "a", "url": "u"},
            "assets": {},
            "scenes": [
                {"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""},
                {"id": "s2", "speaker": "metan", "dialogue": "d2", "body_tex": ""},
            ],
            "segments": {"final_from_scene_id": "s2", "final_until_scene_id": "s1"},
        }
    )
    with pytest.raises(ValueError, match="final"):
        validate_script_for_render(script)
