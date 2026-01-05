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
    return _settings_with_voicevox(tmp_path, voicevox_url="http://localhost:50021")


def _settings_with_voicevox(tmp_path: Path, *, voicevox_url: str) -> Settings:
    return Settings(
        sessions_dir=str(tmp_path / "sessions"),
        cache_dir=str(tmp_path / "_cache"),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url=voicevox_url,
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
async def test_scenes_list_renders(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}/scenes?rev=1")
    assert status == 200
    assert b"\xe3\x82\xb7\xe3\x83\xbc\xe3\x83\xb3\xe4\xb8\x80\xe8\xa6\xa7" in body  # "シーン一覧"


@pytest.mark.anyio
async def test_scenes_editor_missing_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    app = create_app(settings)
    status, _, _ = await asgi_request(app, method="GET", url=f"/sessions/{session_id}/scenes?rev=999")
    assert status == 404


@pytest.mark.anyio
async def test_scene_edit_renders(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}/scenes/s1/edit?rev=1")
    assert status == 200
    assert b"\xe3\x82\xb7\xe3\x83\xbc\xe3\x83\xb3\xe7\xb7\xa8\xe9\x9b\x86" in body  # "シーン編集"


@pytest.mark.anyio
async def test_session_defaults_to_latest_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)
    _write_script(Path(settings.sessions_dir), session_id, revision=2)

    app = create_app(settings)
    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}")
    assert status == 200
    assert b'option value="2" selected' in body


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
        "segments": {"preview_from_scene_id": "s1", "preview_until_scene_id": "s1"},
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


@pytest.mark.anyio
async def test_scenes_save_json_response(tmp_path: Path) -> None:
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
        "segments": {"preview_from_scene_id": "s1", "preview_until_scene_id": "s1"},
    }
    body = urllib.parse.urlencode({"script_json": json.dumps(payload, ensure_ascii=False)}).encode()
    status, _, resp_body = await asgi_request(
        app,
        method="POST",
        url=f"/sessions/{session_id}/scenes/save",
        headers=[
            (b"accept", b"application/json"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 200
    data = json.loads(resp_body.decode("utf-8"))
    assert data["ok"] is True
    assert data["rev"] == 2
    assert data["redirect_url"] == f"/sessions/{session_id}/scenes?rev=2"
    assert (paths.revision_dir(2) / "script.json").exists()


@pytest.mark.anyio
async def test_scenes_update_overwrites_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    payload = {
        "paper": {"title": "t", "authors": "a", "url": "u"},
        "assets": {},
        "scenes": [{"id": "s1", "speaker": "zundamon", "dialogue": "NEW", "body_tex": ""}],
        "segments": {"preview_from_scene_id": "s1", "preview_until_scene_id": "s1"},
    }
    body = urllib.parse.urlencode(
        {
            "script_json": json.dumps(payload, ensure_ascii=False),
            "mode": "update",
            "rev": "1",
        }
    ).encode()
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
    assert headers.get("location") == f"/sessions/{session_id}/scenes?rev=1"
    saved = json.loads((paths.revision_dir(1) / "script.json").read_text(encoding="utf-8"))
    assert saved["scenes"][0]["dialogue"] == "NEW"


@pytest.mark.anyio
async def test_scene_save_json_creates_new_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    body = urllib.parse.urlencode(
        {
            "id": "s1",
            "speaker": "zundamon",
            "dialogue": "changed",
            "body_tex": "x",
            "pre_ms": "1",
            "post_ms": "2",
            "mode": "new",
            "rev": "1",
        }
    ).encode()
    status, _, resp_body = await asgi_request(
        app,
        method="POST",
        url=f"/sessions/{session_id}/scenes/s1/save",
        headers=[
            (b"accept", b"application/json"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 200
    data = json.loads(resp_body.decode("utf-8"))
    assert data["rev"] == 2
    saved = json.loads((paths.revision_dir(2) / "script.json").read_text(encoding="utf-8"))
    assert saved["scenes"][0]["dialogue"] == "changed"


@pytest.mark.anyio
async def test_new_scene_save_json_creates_new_revision(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    app = create_app(settings)
    body = urllib.parse.urlencode(
        {
            "id": "s2",
            "speaker": "metan",
            "dialogue": "d2",
            "body_tex": "",
            "pre_ms": "10",
            "post_ms": "20",
            "mode": "new",
            "rev": "1",
        }
    ).encode()
    status, _, resp_body = await asgi_request(
        app,
        method="POST",
        url=f"/sessions/{session_id}/scenes/new/save",
        headers=[
            (b"accept", b"application/json"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 200
    data = json.loads(resp_body.decode("utf-8"))
    assert data["rev"] == 2
    saved = json.loads((paths.revision_dir(2) / "script.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in saved["scenes"]] == ["s1", "s2"]


@pytest.mark.anyio
async def test_scenes_voice_preview_returns_503_when_voicevox_unavailable(tmp_path: Path) -> None:
    # Force an unreachable URL so the test never depends on a local VOICEVOX process.
    settings = _settings_with_voicevox(tmp_path, voicevox_url="http://127.0.0.1:1")
    app = create_app(settings)

    body = urllib.parse.urlencode({"speaker": "zundamon", "dialogue": "hello"}).encode()
    status, _, resp_body = await asgi_request(
        app,
        method="POST",
        url="/sessions/20250101-000000-ABCDEF/scenes/voice/preview",
        headers=[
            (b"accept", b"application/json"),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 503
    data = json.loads(resp_body.decode("utf-8"))
    assert "VOICEVOX" in data["detail"]
