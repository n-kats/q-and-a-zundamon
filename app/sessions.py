from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import secrets
import string

from .config import settings


BASE32_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_session_id(now: datetime | None = None) -> str:
    now = now or datetime.now()  # container timezone should be JST in ops; treat as JST
    ts = now.strftime("%Y%m%d-%H%M%S")
    suffix = "".join(secrets.choice(BASE32_ALPHABET) for _ in range(6))
    return f"{ts}-{suffix}"


@dataclass(frozen=True)
class SessionPaths:
    session_id: str
    root: Path
    meta_dir: Path
    revisions_dir: Path
    renders_dir: Path

    def revision_dir(self, revision: int) -> Path:
        return self.revisions_dir / str(revision)


def get_session_paths(session_id: str) -> SessionPaths:
    root = Path(settings.sessions_dir) / session_id
    return SessionPaths(
        session_id=session_id,
        root=root,
        meta_dir=root / "meta",
        revisions_dir=root / "revisions",
        renders_dir=root / "renders",
    )


def ensure_session_dirs(paths: SessionPaths) -> None:
    paths.meta_dir.mkdir(parents=True, exist_ok=True)
    paths.revisions_dir.mkdir(parents=True, exist_ok=True)
    paths.renders_dir.mkdir(parents=True, exist_ok=True)


def list_sessions() -> list[str]:
    sessions_root = Path(settings.sessions_dir)
    if not sessions_root.exists():
        return []
    return sorted([p.name for p in sessions_root.iterdir() if p.is_dir()], reverse=True)

