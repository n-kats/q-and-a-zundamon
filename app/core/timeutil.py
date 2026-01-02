from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


JST = ZoneInfo("Asia/Tokyo")


def ensure_jst(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=JST)
    return dt.astimezone(JST)


def now_jst() -> datetime:
    return datetime.now(JST)


def now_jst_iso(*, timespec: str = "seconds") -> str:
    return now_jst().isoformat(timespec=timespec)
