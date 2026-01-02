from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .sessions import SessionPaths, new_session_id
from .timeutil import now_jst_iso


RunStatus = Literal["queued", "running", "succeeded", "failed"]


class RenderRun(BaseModel):
    run_id: str
    session_id: str
    revision: int
    preview: bool

    status: RunStatus = "queued"
    requested_at: str
    started_at: str | None = None
    finished_at: str | None = None
    duration_ms: int | None = None

    output_path: str | None = None
    artifacts: list[str] = Field(default_factory=list)

    error_type: str | None = None
    error_message: str | None = None


def _now_iso() -> str:
    return now_jst_iso()


def run_json_path(paths: SessionPaths, run_id: str) -> Path:
    return paths.runs_dir / f"{run_id}.json"


def run_log_path(paths: SessionPaths, run_id: str) -> Path:
    return paths.runs_dir / f"{run_id}.log"


def create_run(paths: SessionPaths, *, revision: int, preview: bool) -> RenderRun:
    run_id = new_session_id()
    return RenderRun(
        run_id=run_id,
        session_id=paths.session_id,
        revision=revision,
        preview=preview,
        status="queued",
        requested_at=_now_iso(),
    )


def write_run(paths: SessionPaths, run: RenderRun) -> None:
    paths.runs_dir.mkdir(parents=True, exist_ok=True)
    run_json_path(paths, run.run_id).write_text(
        run.model_dump_json(indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def append_run_log(paths: SessionPaths, run_id: str, line: str) -> None:
    paths.runs_dir.mkdir(parents=True, exist_ok=True)
    p = run_log_path(paths, run_id)
    with p.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def list_runs(paths: SessionPaths, *, limit: int = 20) -> list[RenderRun]:
    if not paths.runs_dir.exists():
        return []
    runs: list[RenderRun] = []
    for p in sorted(paths.runs_dir.glob("*.json"), key=lambda x: x.name, reverse=True)[:limit]:
        try:
            runs.append(RenderRun.model_validate_json(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return runs


class RunTimer:
    def __init__(self) -> None:
        self._start = time.monotonic()

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self._start) * 1000)


def record_exception(run: RenderRun, exc: Exception) -> None:
    run.error_type = type(exc).__name__
    run.error_message = str(exc)


def format_traceback() -> str:
    return traceback.format_exc()
