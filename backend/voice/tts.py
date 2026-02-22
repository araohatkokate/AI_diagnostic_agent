"""
Text-to-speech layer — ElevenLabs TTS.
Returns raw MP3 bytes for a given text string.
"""
from __future__ import annotations
import httpx
from config import settings


async def synthesize(text: str) -> bytes:
    """
    Convert text to speech using ElevenLabs.
    Returns MP3 audio bytes.
    Raises if ELEVENLABS_API_KEY is not set.
    """
    if not settings.elevenlabs_api_key:
        raise RuntimeError("ELEVENLABS_API_KEY not configured")

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}",
            headers={
                "xi-api-key": settings.elevenlabs_api_key,
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "model_id": "eleven_turbo_v2_5",   # lowest latency, high quality
                "voice_settings": {
                    "stability": 0.55,
                    "similarity_boost": 0.80,
                    "style": 0.10,
                    "use_speaker_boost": True,
                },
            },
        )
        response.raise_for_status()
        return response.content
