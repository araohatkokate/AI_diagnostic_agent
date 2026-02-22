import os
import json
from dotenv import load_dotenv
from fastapi import FastAPI, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from openai import OpenAI
import requests

load_dotenv()
print("ELEVENLABS_API_KEY set?", bool(os.getenv("ELEVENLABS_API_KEY")))
print("ELEVENLABS_VOICE_ID:", os.getenv("ELEVENLABS_VOICE_ID"))
# -----------------------------
# Featherless (LLM)
# -----------------------------
FEATHERLESS_API_KEY = os.getenv("FEATHERLESS_API_KEY")
FEATHERLESS_BASE_URL = os.getenv("FEATHERLESS_BASE_URL", "https://api.featherless.ai/v1")
FEATHERLESS_MODEL = os.getenv("FEATHERLESS_MODEL", "deepseek-ai/DeepSeek-V3.2")

llm_client = OpenAI(api_key=FEATHERLESS_API_KEY, base_url=FEATHERLESS_BASE_URL)

# -----------------------------
# ElevenLabs (TTS)
# -----------------------------
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")  # set in .env for consistency
ELEVENLABS_MODEL_ID = os.getenv("ELEVENLABS_MODEL_ID", "eleven_v3")

app = FastAPI()

# Allow your Next.js frontend (localhost:3000) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class AnalyzeRequest(BaseModel):
    transcript: str = Field(..., min_length=10)

class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1)
    # Optional overrides
    voice_id: str | None = None


def chat_json(system_prompt: str, user_prompt: str, temperature: float = 0.2) -> dict:
    """
    Calls Featherless (OpenAI-compatible) and forces JSON output.
    Retries if the model returns invalid JSON.
    """
    last_text = ""
    for _ in range(2):
        resp = llm_client.chat.completions.create(
            model=FEATHERLESS_MODEL,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        last_text = resp.choices[0].message.content.strip()

        # Try direct JSON parse
        try:
            return json.loads(last_text)
        except Exception:
            # Try to extract JSON substring
            start = last_text.find("{")
            end = last_text.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(last_text[start : end + 1])
                except Exception:
                    pass

    return {"error": "Model did not return valid JSON", "raw": last_text}


def chat_text(system_prompt: str, user_prompt: str, temperature: float = 0.4) -> str:
    """Simple text response (not JSON)."""
    resp = llm_client.chat.completions.create(
        model=FEATHERLESS_MODEL,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return resp.choices[0].message.content.strip()


@app.get("/health")
def health():
    return {
        "ok": True,
        "model": FEATHERLESS_MODEL,
        "tts_configured": bool(ELEVENLABS_API_KEY),
    }


@app.post("/analyze")
def analyze(req: AnalyzeRequest):
    transcript = req.transcript.strip()

    # STEP 1: Extract structured EMR
    emr = chat_json(
        system_prompt=(
            "You are a clinical documentation assistant. "
            "Return ONLY valid JSON. No markdown, no commentary."
        ),
        user_prompt=f"""
Extract a structured EMR summary from this transcript.

Transcript:
{transcript}

Return JSON with EXACT keys:
- chief_complaint (string)
- symptoms (array of objects: name, duration, severity, notes)
- vitals (object: bp, hr, temp, spo2) (empty strings if not mentioned)
- medications (array of strings)
- allergies (array of strings)
- history (object: pmh, psh, family, social) (arrays of strings)
- assessment (string)
""",
    )

    # STEP 2: Differential diagnosis + red flags
    differential = chat_json(
        system_prompt=(
            "You are a careful clinical reasoning assistant. "
            "Return ONLY valid JSON. No markdown."
        ),
        user_prompt=f"""
Using the structured EMR below, produce a differential diagnosis.

EMR JSON:
{json.dumps(emr)}

Return JSON with EXACT keys:
- differential (array of up to 3 objects: condition, confidence (0-1), evidence (array of strings), missing_questions (array of strings))
- red_flags (array of strings)
""",
    )

    # STEP 3: ICD suggestions + suggested treatments
    icd = chat_json(
        system_prompt=(
            "You help map clinical presentations to likely ICD-10 codes. "
            "Return ONLY valid JSON. No markdown."
        ),
        user_prompt=f"""
Given the EMR and differential, suggest likely ICD-10 codes and general treatment ideas.
This is for a hackathon demo; do NOT claim clinical certainty.

EMR JSON:
{json.dumps(emr)}

Differential JSON:
{json.dumps(differential)}

Return JSON with EXACT keys:
- icd_suggestions (array of up to 3 objects: icd_code, label, reason)
- suggested_treatments (array of strings)
- cautions (array of strings)
""",
    )

    # STEP 4: Patient-friendly summary (stored / viewable)
    patient_summary = chat_text(
        system_prompt=(
            "You write patient-friendly explanations in simple language. "
            "Do NOT provide medical advice. Encourage seeing a clinician."
        ),
        user_prompt=f"""
Write a patient-friendly summary based on:

EMR:
{json.dumps(emr)}

Differential:
{json.dumps(differential)}

Include:
- what the symptoms might mean (plain English)
- what to do next (safe steps)
- when to seek urgent care (based on red flags if present)
""",
        temperature=0.4,
    )

    # ✅ STEP 5: Spoken conversational script (SHORT, for voice)
    # This is what you should send to ElevenLabs and speak out loud.
    spoken_response = chat_text(
        system_prompt=(
            "You are a calm, empathetic medical assistant speaking directly to a patient. "
            "Keep it conversational and reassuring. "
            "Use simple language. "
            "Do NOT provide medical advice or diagnosis certainty. "
            "End with 1–2 short follow-up questions. "
            "Return ONLY the script text. No bullets, no headings."
        ),
        user_prompt=f"""
Create a SHORT voice script (max 3-5 sentences) based on this info.

Patient Summary:
{patient_summary}

Differential:
{json.dumps(differential)}

Red Flags:
{json.dumps(differential.get("red_flags", []))}

Goal:
- Sound like a real assistant talking to the patient.
- Mention what this could be *in general terms*.
- Suggest safe next steps like: "consider seeing a clinician", "monitor symptoms".
- Mention urgent care only if red flags exist.
- Ask 1–2 follow-up questions at the end.
""",
        temperature=0.6,
    )

    return {
        "emr": emr,
        "differential": differential,
        "icd": icd,
        "patient_summary": patient_summary,
        "spoken_response": spoken_response,  # ✅ new
    }


@app.post("/tts")
def tts(req: TTSRequest):
    """
    Convert text -> speech using ElevenLabs and return MP3 bytes.
    """
    if not ELEVENLABS_API_KEY:
        raise HTTPException(status_code=400, detail="ELEVENLABS_API_KEY not set in backend .env")

    voice_id = (req.voice_id or ELEVENLABS_VOICE_ID).strip()
    if not voice_id:
        raise HTTPException(status_code=400, detail="ELEVENLABS_VOICE_ID not set. Add it to .env or pass voice_id in request.")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }

    payload = {
        "text": req.text,
        "model_id": ELEVENLABS_MODEL_ID,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75,
        },
    }

    r = requests.post(url, headers=headers, json=payload, timeout=60)

    # Surface ElevenLabs error as non-200 so frontend + Swagger clearly see failure
    if not r.ok:
        raise HTTPException(status_code=r.status_code, detail=r.text)

    # ✅ audio bytes
    return Response(content=r.content, media_type="audio/mpeg")