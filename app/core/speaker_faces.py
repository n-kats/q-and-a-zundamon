from __future__ import annotations


SPEAKER_FACE_ASSET_NAME: dict[str, str] = {
    "zundamon": "zundamon_sakamoto_ahiru",
    "metan": "metan_sakamoto_ahiru",
    "tsumugi": "tsumugi_sakamoto_ahiru",
}

def speaker_face_asset_name(speaker: str) -> str:
    return SPEAKER_FACE_ASSET_NAME[speaker]
