from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import secrets
from typing import cast

from .config import Settings
from .timeutil import ensure_jst, now_jst


BASE32_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_NOW_SENTINEL = object()


def new_session_id(now: datetime | object = _NOW_SENTINEL) -> str:
    if now is _NOW_SENTINEL:
        dt = now_jst()
    else:
        dt = ensure_jst(cast(datetime, now))

    ts = dt.strftime("%Y%m%d-%H%M%S")
    suffix = "".join(secrets.choice(BASE32_ALPHABET) for _ in range(6))
    return f"{ts}-{suffix}"


@dataclass(frozen=True)
class SessionPaths:
    session_id: str
    root: Path
    meta_dir: Path
    runs_dir: Path
    revisions_dir: Path
    renders_dir: Path

    def revision_dir(self, revision: int) -> Path:
        return self.revisions_dir / str(revision)


def get_session_paths(session_id: str, *, settings: Settings) -> SessionPaths:
    root = Path(settings.sessions_dir) / session_id
    return SessionPaths(
        session_id=session_id,
        root=root,
        meta_dir=root / "meta",
        runs_dir=root / "meta" / "runs",
        revisions_dir=root / "revisions",
        renders_dir=root / "renders",
    )


def ensure_session_dirs(paths: SessionPaths) -> None:
    paths.meta_dir.mkdir(parents=True, exist_ok=True)
    paths.runs_dir.mkdir(parents=True, exist_ok=True)
    paths.revisions_dir.mkdir(parents=True, exist_ok=True)
    paths.renders_dir.mkdir(parents=True, exist_ok=True)


def list_sessions(*, settings: Settings) -> list[str]:
    sessions_root = Path(settings.sessions_dir)
    if not sessions_root.exists():
        return []
    return sorted([p.name for p in sessions_root.iterdir() if p.is_dir()], reverse=True)


def list_revisions(paths: SessionPaths) -> list[int]:
    if not paths.revisions_dir.exists():
        return []
    out: list[int] = []
    for p in paths.revisions_dir.iterdir():
        if not p.is_dir():
            continue
        try:
            out.append(int(p.name))
        except ValueError:
            continue
    return sorted(out)


def latest_revision(paths: SessionPaths) -> int | None:
    revs = list_revisions(paths)
    return revs[-1] if revs else None


def next_revision_number(paths: SessionPaths) -> int:
    current = latest_revision(paths)
    return 1 if current is None else current + 1
