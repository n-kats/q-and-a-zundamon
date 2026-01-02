from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse


_NEW_STYLE_ID_RE = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$", re.IGNORECASE)
_OLD_STYLE_ID_RE = re.compile(r"^[a-z-]+(\.[A-Z]{2})?/\d{7}(v\d+)?$", re.IGNORECASE)


@dataclass(frozen=True)
class PaperMetadata:
    title: str
    authors: str
    url: str


def extract_arxiv_id(url_or_id: str) -> Optional[str]:
    s = (url_or_id or "").strip()
    if not s:
        return None

    if s.lower().startswith("arxiv:"):
        s = s.split(":", 1)[1].strip()

    # Already looks like an arXiv id.
    if _NEW_STYLE_ID_RE.fullmatch(s) or _OLD_STYLE_ID_RE.fullmatch(s):
        return s

    # Parse common arxiv.org URLs.
    try:
        u = urlparse(s)
    except ValueError:
        return None

    host = (u.hostname or "").lower()
    if host not in {"arxiv.org", "www.arxiv.org"}:
        return None

    path = (u.path or "").strip("/")
    if not path:
        return None

    # /abs/<id> or /pdf/<id>.pdf
    parts = path.split("/")
    if parts[0] not in {"abs", "pdf"}:
        return None
    if len(parts) < 2:
        return None

    candidate = parts[1]
    if candidate.endswith(".pdf"):
        candidate = candidate[: -len(".pdf")]

    if _NEW_STYLE_ID_RE.fullmatch(candidate) or _OLD_STYLE_ID_RE.fullmatch(candidate):
        return candidate
    return None


def arxiv_pdf_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/pdf/{arxiv_id}.pdf"

