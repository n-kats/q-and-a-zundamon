from __future__ import annotations

import json
from pathlib import Path

from app.core.qa_autogen import resolve_qa_autogen_base_revision
from app.core.sessions import ensure_session_dirs, get_session_paths
from app.core.config import Settings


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
        "scenes": [{"id": "s1", "speaker": "zundamon", "dialogue": "d1", "body_tex": ""}],
        "segments": {},
    }
    rev_dir = paths_root / session_id / "revisions" / str(revision)
    rev_dir.mkdir(parents=True, exist_ok=True)
    (rev_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")


def test_resolve_qa_autogen_base_revision_walks_back(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)

    # rev2 is an autogen output
    _write_script(Path(settings.sessions_dir), session_id, revision=2)
    (paths.revision_dir(2) / "qa_autogen_questions.json").write_text("{}", encoding="utf-8")

    assert resolve_qa_autogen_base_revision(paths, requested_rev=2) == 1


def test_resolve_qa_autogen_base_revision_uses_meta(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    session_id = "20250101-000000-ABCDEF"
    paths = get_session_paths(session_id, settings=settings)
    ensure_session_dirs(paths)
    _write_script(Path(settings.sessions_dir), session_id, revision=1)
    _write_script(Path(settings.sessions_dir), session_id, revision=2)

    (paths.revision_dir(2) / "qa_autogen_questions.json").write_text("{}", encoding="utf-8")
    (paths.revision_dir(2) / "qa_autogen_meta.json").write_text(
        json.dumps({"requested_rev": 2, "base_rev": 1}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    assert resolve_qa_autogen_base_revision(paths, requested_rev=2) == 1

