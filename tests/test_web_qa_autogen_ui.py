from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.sessions import ensure_session_dirs, get_session_paths
from app.web.routes import create_app
from tests._asgi import asgi_request


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        sessions_dir=str(tmp_path / "sessions"),
        cache_dir=str(tmp_path / "_cache"),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url="http://localhost:50021",
        app_port=8000,
        app_host="127.0.0.1",
    )


def _write_script(paths_root: Path, session_id: str, revision: int) -> None:
    script = {
        "paper": {"title": "t", "authors": "a", "url": "u"},
        "assets": {},
        "scenes": [
            {
                "id": "s1",
                "speaker": "zundamon",
                "dialogue": "d1",
                "body_tex": "x",
                "timing": {"pre_ms": 1, "post_ms": 2},
            }
        ],
        "segments": {
            "preview_from_scene_id": "s1",
            "preview_until_scene_id": "s1",
            "final_from_scene_id": "s1",
            "final_until_scene_id": "s1",
        },
    }
    rev_dir = paths_root / session_id / "revisions" / str(revision)
    rev_dir.mkdir(parents=True, exist_ok=True)
    (rev_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.anyio
async def test_session_renders_autogen_section_and_results(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    qa = {
        "questions": [
            {
                "id": "q1",
                "difficulty": 1,
                "question": "a？",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 1, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": "paragraph", "note": None}],
            },
            {
                "id": "q2",
                "difficulty": 2,
                "question": "b？",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 2, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": "figure", "note": None}],
            },
            {
                "id": "q3",
                "difficulty": 3,
                "question": "c？",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 3, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": None, "note": None}],
            },
        ]
    }
    (paths.revision_dir(1) / "qa_autogen_questions.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}?rev=1")
    assert status == 200
    assert b"\xe8\x87\xaa\xe5\x8b\x95\xe8\xb3\xaa\xe5\x95\x8f\xe7\x94\x9f\xe6\x88\x90" in body  # "自動質問生成"
    assert b"difficulty 1" in body
    assert b"difficulty 2" in body
    assert b"difficulty 3" in body


@pytest.mark.anyio
async def test_session_hides_first_scene_thumb_until_generation_progresses(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    # Even if a thumb exists on disk, the session page should not show it until
    # some generation progress is available (e.g., qa_autogen_questions.json).
    thumb = paths.revision_dir(1) / "build" / "slide_0001.png"
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"x")

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}?rev=1")
    assert status == 200
    assert b"slide_0001.png" not in body

    qa = {
        "questions": [
            {
                "id": "q1",
                "difficulty": 1,
                "question": "a？",
                "reaction": "r",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 1, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": "paragraph", "note": None}],
            },
            {
                "id": "q2",
                "difficulty": 2,
                "question": "b？",
                "reaction": "r",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 2, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": "figure", "note": None}],
            },
            {
                "id": "q3",
                "difficulty": 3,
                "question": "c？",
                "reaction": "r",
                "expected_output": "one_sentence",
                "hints": ["h1", "h2", "h3"],
                "answer_checklist": ["c1", "c2"],
                "evidence": [{"page": 3, "bbox": [0.1, 0.1, 0.2, 0.2], "kind": None, "note": None}],
            },
        ]
    }
    (paths.revision_dir(1) / "qa_autogen_questions.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}?rev=1")
    assert status == 200
    assert b"slide_0001.png" in body
