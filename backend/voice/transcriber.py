"""
Voice transcription layer — ElevenLabs Scribe (primary) with Whisper fallback.
"""
from __future__ import annotations
import io
import httpx
import aiofiles
from config import settings


async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.webm") -> str:
    """
    Transcribe audio bytes via ElevenLabs Scribe (if key configured),
    otherwise fall back to OpenAI Whisper via OpenRouter.
    """
    if settings.elevenlabs_api_key:
        return await _transcribe_elevenlabs(audio_bytes, filename)
    return await _transcribe_whisper(audio_bytes, filename)


async def _transcribe_elevenlabs(audio_bytes: bytes, filename: str) -> str:
    """ElevenLabs Scribe v1 — highest quality STT."""
    # Ensure a supported extension so ElevenLabs can detect format
    if not any(filename.endswith(ext) for ext in (".webm", ".mp3", ".wav", ".m4a", ".ogg")):
        filename = "audio.webm"
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": settings.elevenlabs_api_key},
            files={"file": (filename, io.BytesIO(audio_bytes))},
            data={"model_id": "scribe_v1", "language_code": "en"},
        )
        if not response.is_success:
            raise RuntimeError(
                f"ElevenLabs STT error {response.status_code}: {response.text[:300]}"
            )
        result = response.json()
        return result.get("text", "").strip()


async def _transcribe_whisper(audio_bytes: bytes, filename: str) -> str:
    """OpenAI Whisper fallback (requires a real OpenAI key, not OpenRouter)."""
    from openai import AsyncOpenAI
    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        base_url="https://api.openai.com/v1",
    )
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = filename
    response = await client.audio.transcriptions.create(
        model="whisper-1",
        file=audio_file,
        response_format="text",
        language="en",
        temperature=0,
        prompt=(
            "This is an emergency call. The speaker may be describing medical symptoms, "
            "injuries, age, location, and urgency. Transcribe accurately."
        ),
    )
    return response.strip() if isinstance(response, str) else response.text.strip()


async def transcribe_file(filepath: str) -> str:
    """Convenience wrapper: read file from disk, then transcribe."""
    async with aiofiles.open(filepath, "rb") as f:
        data = await f.read()
    filename = filepath.split("/")[-1]
    return await transcribe_audio(data, filename)
