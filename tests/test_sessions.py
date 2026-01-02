import re

from app.core.sessions import BASE32_ALPHABET, new_session_id


def test_new_session_id_format() -> None:
    sid = new_session_id()
    assert re.fullmatch(r"\d{8}-\d{6}-[A-Z2-9]{6}", sid)
    suffix = sid.split("-")[-1]
    assert len(suffix) == 6
    assert all(ch in BASE32_ALPHABET for ch in suffix)
