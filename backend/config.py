from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openai_api_key: str = ""
    llm_base_url: str = "https://openrouter.ai/api/v1"  # OpenRouter endpoint
    google_maps_api_key: str = ""          # optional, falls back to sim
    model_extraction: str = "openai/gpt-4o"
    model_summary: str = "openai/gpt-4o"
    model_conversation: str = "openai/gpt-4o"
    whisper_model: str = "whisper-1"       # openai api whisper
    chroma_persist_path: str = "./chroma_db"
    hospitals_path: str = "./data/hospitals.json"
    avg_ambulance_speed_kmh: float = 60.0  # default sim speed
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:5174", "http://localhost:3000"]

    # ── ElevenLabs voice (STT + TTS) ─────────────────────────────────────────
    elevenlabs_api_key: str = ""          # from elevenlabs.io → Profile → API Keys
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"  # Rachel — free tier default

    # ── Twilio voice agent ────────────────────────────────────────────────────
    twilio_account_sid: str = ""          # from Twilio console
    twilio_auth_token: str = ""           # from Twilio console
    twilio_phone_number: str = ""         # your Twilio number e.g. +15551234567
    # Public HTTPS base URL where Twilio can reach this server.
    # In dev use ngrok: e.g. https://abc123.ngrok.io
    public_base_url: str = "http://localhost:8000"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
