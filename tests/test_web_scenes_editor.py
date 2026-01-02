from __future__ import annotations

import json
from pathlib import Path
import urllib.parse

import pytest

from app.core.config import Settings
from app.core.sessions import ensure_session_dirs, get_session_paths
from app.web.routes import create_app
from tests._asgi import asgi_request


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        sessions_dir=str(tmp_path / "sessions"),
        cache_dir=str(tmp_path / "_cache"),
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
        "segments": {"preview_until_scene_id": "s1"},
    }
    rev_dir = paths_root / session_id / "revisions" / str(revision)
    rev_dir.mkdir(parents=True, exist_ok=True)
    (rev_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.anyio
async def test_scenes_editor_renders(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}/scenes?rev=1")
    assert status == 200
    assert b"\xe3\x82\xb7\xe3\x83\xbc\xe3\x83\xb3\xe7\xb7\xa8\xe9\x9b\x86" in body  # "シーン編集"


@pytest.mark.anyio
async def test_scenes_editor_missing_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    app = create_app(settings)
    status, _, _ = await asgi_request(app, method="GET", url=f"/sessions/{session_id}/scenes?rev=999")
    assert status == 404


@pytest.mark.anyio
async def test_scenes_save_creates_new_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    payload = {
        "paper": {"title": "t", "authors": "a", "url": "u"},
        "assets": {},
        "scenes": [{"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""}],
        "segments": {"preview_until_scene_id": "s1"},
    }
    body = urllib.parse.urlencode({"script_json": json.dumps(payload, ensure_ascii=False)}).encode()
    status, headers, _ = await asgi_request(
        app,
        method="POST",
        url=f"/sessions/{session_id}/scenes/save",
        headers=[
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 303
    assert headers.get("location") == f"/sessions/{session_id}/scenes?rev=2"
    assert (paths.revision_dir(2) / "script.json").exists()
