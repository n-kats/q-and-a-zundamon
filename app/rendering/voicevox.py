from __future__ import annotations

from dataclasses import dataclass

import httpx

from ..core.config import Settings


@dataclass(frozen=True)
class VoicevoxSpeaker:
    name: str
    speaker_id: int


def _preferred_voice_name(speaker_key: str) -> str:
    return {
        "zundamon": "ずんだもん",
        "metan": "四国めたん",
        "tsumugi": "春日部つむぎ",
    }[speaker_key]


async def resolve_speaker_id(speaker_key: str, *, settings: Settings) -> int:
    return await resolve_speaker_id_with_base_url(speaker_key, base_url=settings.voicevox_url)


async def resolve_speaker_id_with_base_url(speaker_key: str, *, base_url: str) -> int:
    preferred = _preferred_voice_name(speaker_key)
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(f"{base_url.rstrip('/')}/speakers")
        resp.raise_for_status()
        speakers = resp.json()

    for speaker in speakers:
        if speaker.get("name") != preferred:
            continue
        styles = speaker.get("styles", [])
        if not styles:
            break
        return int(styles[0]["id"])

    # Fallback: first available style id
    for speaker in speakers:
        styles = speaker.get("styles", [])
        if styles:
            return int(styles[0]["id"])

    raise RuntimeError("VOICEVOX: no speakers/styles found")


async def synthesize_wav(text: str, speaker_id: int, *, settings: Settings) -> bytes:
    return await synthesize_wav_with_base_url(text, speaker_id=speaker_id, base_url=settings.voicevox_url)


async def synthesize_wav_with_base_url(text: str, speaker_id: int, *, base_url: str) -> bytes:
    async with httpx.AsyncClient(timeout=30.0) as client:
        q = await client.post(
            f"{base_url.rstrip('/')}/audio_query",
            params={"text": text, "speaker": speaker_id},
        )
        q.raise_for_status()
        synthesis = await client.post(
            f"{base_url.rstrip('/')}/synthesis",
            params={"speaker": speaker_id},
            content=q.content,
            headers={"Content-Type": "application/json"},
        )
        synthesis.raise_for_status()
        return synthesis.content
