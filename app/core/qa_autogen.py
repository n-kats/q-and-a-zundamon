from __future__ import annotations

import json

from .sessions import SessionPaths


def resolve_qa_autogen_base_revision(paths: SessionPaths, requested_rev: int) -> int:
    """
    Resolve a stable "base revision" for QA autogen.

    If the requested revision is itself a QA-autogen output, repeated autogen runs
    should not keep appending previously generated QA scenes. We pick the most
    recent revision <= requested_rev that has script.json but does NOT have
    qa_autogen_questions.json.

    If a revision already records its base via qa_autogen_meta.json, that takes precedence.
    """
    if requested_rev <= 0:
        return 0

    rev_dir = paths.revision_dir(requested_rev)
    meta_path = rev_dir / "qa_autogen_meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            base_rev = int(meta.get("base_rev"))
            if base_rev >= 0:
                return base_rev
        except Exception:
            pass

    for rev in range(requested_rev, 0, -1):
        d = paths.revision_dir(rev)
        if not d.exists():
            continue
        if not (d / "script.json").exists():
            continue
        if (d / "qa_autogen_questions.json").exists():
            continue
        return rev

    return requested_rev
