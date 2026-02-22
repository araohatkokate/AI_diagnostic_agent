"""
Voice transcription layer — wraps OpenAI Whisper API.
Accepts raw audio bytes or a file path and returns transcript text.
"""
from __future__ import annotations
import io
import aiofiles
from openai import AsyncOpenAI
from config import settings

# Singleton client — reuse the same HTTP connection pool across all calls
_client: AsyncOpenAI | None = None

def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _client


async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.webm") -> str:
    """
    Send raw audio bytes to OpenAI Whisper and return the transcript.
    Supports webm, mp4, wav, m4a, ogg, mp3, flac.
    """
    client = _get_client()

    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = filename  # OpenAI SDK reads the .name attribute for MIME type

    response = await client.audio.transcriptions.create(
        model=settings.whisper_model,
        file=audio_file,
        response_format="text",
        language="en",
        temperature=0,          # deterministic decoding — faster on the API side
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
