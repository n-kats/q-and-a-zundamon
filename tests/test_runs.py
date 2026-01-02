from __future__ import annotations

from pathlib import Path

from app.core.runs import RenderRun, append_run_log, list_runs, run_log_path, write_run
from app.core.sessions import SessionPaths, ensure_session_dirs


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


def test_write_and_list_runs_sorted(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_session_dirs(paths)

    r1 = RenderRun(
        run_id="20250101-000000-AAAAAA",
        session_id="S1",
        revision=1,
        preview=True,
        status="succeeded",
        requested_at="2025-01-01T00:00:00",
    )
    r2 = RenderRun(
        run_id="20250102-000000-BBBBBB",
        session_id="S1",
        revision=1,
        preview=False,
        status="failed",
        requested_at="2025-01-02T00:00:00",
    )
    write_run(paths, r1)
    write_run(paths, r2)

    runs = list_runs(paths)
    assert [r.run_id for r in runs[:2]] == [r2.run_id, r1.run_id]


def test_append_run_log_appends(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    ensure_session_dirs(paths)

    run_id = "20250101-000000-CCCCCC"
    append_run_log(paths, run_id, "line1")
    append_run_log(paths, run_id, "line2")

    log_text = run_log_path(paths, run_id).read_text(encoding="utf-8")
    assert "line1\n" in log_text
    assert "line2\n" in log_text
