from __future__ import annotations

from dataclasses import dataclass

import anyio


@dataclass(frozen=True)
class ArxivMetadata:
    title: str
    authors: list[str]
    abs_url: str
    pdf_url: str


def _fetch_arxiv_metadata_sync(arxiv_id: str) -> ArxivMetadata:
    import arxiv  # imported lazily so non-arXiv flows don't require it at import time

    client = arxiv.Client()
    search = arxiv.Search(id_list=[arxiv_id])
    try:
        result = next(client.results(search))
    except StopIteration as e:
        raise ValueError("arXiv entry not found") from e

    title = (result.title or "").strip()
    if not title:
        raise ValueError("arXiv title not found")

    authors = [a.name for a in (result.authors or []) if getattr(a, "name", "").strip()]
    if not authors:
        raise ValueError("arXiv authors not found")

    abs_url = getattr(result, "entry_id", "") or f"https://arxiv.org/abs/{arxiv_id}"
    pdf_url = getattr(result, "pdf_url", "") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    return ArxivMetadata(title=title, authors=authors, abs_url=abs_url, pdf_url=pdf_url)


async def fetch_arxiv_metadata(arxiv_id: str) -> ArxivMetadata:
    return await anyio.to_thread.run_sync(_fetch_arxiv_metadata_sync, arxiv_id)

