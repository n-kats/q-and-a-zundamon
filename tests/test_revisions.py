from __future__ import annotations

from pathlib import Path

from app.core.sessions import SessionPaths, ensure_session_dirs, list_revisions, next_revision_number


def _paths(tmp_path: Path) -> SessionPaths:
    root = tmp_path / "sessions" / "S1"
    return SessionPaths(
        session_id="S1",
        root=root,
        meta_dir=root / "meta",
        runs_dir=root / "meta" / "runs",
        revisions_dir=root / "revisions",
        renders_dir=root / "renders",
    )


def test_list_revisions_and_next_revision_number(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_session_dirs(paths)

    assert list_revisions(paths) == []
    assert next_revision_number(paths) == 1

    (paths.revision_dir(1)).mkdir(parents=True, exist_ok=True)
    (paths.revision_dir(3)).mkdir(parents=True, exist_ok=True)
    (paths.revisions_dir / "not-a-number").mkdir(parents=True, exist_ok=True)

    assert list_revisions(paths) == [1, 3]
    assert next_revision_number(paths) == 4
