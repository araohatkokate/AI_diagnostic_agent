# 🚑 AI Emergency Triage & Hospital Routing Agent

> Real-time, voice-based AI that listens to emergency calls, extracts a structured patient profile, predicts clinical severity, matches the optimal hospital, calculates ETA, and generates an ER handoff summary — all in under 10 seconds.

---

## System Architecture

```
Voice Input (mic / audio file)
       ↓
 Whisper STT  ──────────────────────────────────── Live Transcript
       ↓
 Patient Extraction Agent (GPT-4o)  ──────────── Structured JSON Profile
       ↓
 RAG Retrieval (ChromaDB + ESI Guidelines)  ───── Clinical Context
       ↓
 Triage Severity Engine (Rule-Based + LLM)  ───── ESI Level 1–5 + Red Flags
       ↓
 Hospital Matching Engine  ──────────────────────  Top-2 Recommendations
       ↓
 ETA Estimation (Google Maps / Simulated)  ─────── Minutes to arrival
       ↓
 ER Handoff Summary Generator (GPT-4o)  ────────── Clinical intake note
```

All steps stream over **WebSocket** to the frontend in real-time.

---

## Tech Stack

| Layer    | Technology                                  |
| -------- | ------------------------------------------- |
| Frontend | React 18 + Vite + TypeScript + Tailwind CSS |
| Backend  | FastAPI + Python 3.11                       |
| STT      | OpenAI Whisper API                          |
| LLM      | GPT-4o (extraction + summary)               |
| RAG      | ChromaDB + sentence-transformers            |
| Triage   | ESI rule-based engine                       |
| ETA      | Google Maps API / haversine fallback        |
| Realtime | WebSocket (FastAPI + native browser WS)     |

---

## Setup

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and set your OPENAI_API_KEY

python main.py
# Server runs on http://localhost:8000
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
# App runs on http://localhost:5173
```

---

## API Reference

| Method | Path                | Description                                   |
| ------ | ------------------- | --------------------------------------------- |
| `GET`  | `/health`           | Health check                                  |
| `GET`  | `/api/hospitals`    | List all hospitals in the database            |
| `POST` | `/api/triage/text`  | Run full pipeline from plain text transcript  |
| `POST` | `/api/triage/voice` | Upload audio → Whisper → full pipeline        |
| `WS`   | `/ws/{session_id}`  | Real-time event stream for all pipeline steps |

### POST `/api/triage/text` body

```json
{
  "transcript": "My husband is 58, crushing chest pain for 20 min...",
  "session_id": "optional-uuid",
  "origin_lat": 40.7128,
  "origin_lng": -74.0059
}
```

### WebSocket Events (streamed per step)

```json
{ "step": "transcript", "data": { "transcript": "..." }, "session_id": "..." }
{ "step": "patient",    "data": { "age": 58, "symptoms": [...], ... } }
{ "step": "triage",     "data": { "severity_level": 1, "red_flags": [...], ... } }
{ "step": "hospitals",  "data": { "recommendations": [...] } }
{ "step": "eta",        "data": { "eta_minutes": 7.2, "method": "simulated" } }
{ "step": "summary",    "data": { "full_text": "PATIENT: ...", ... } }
{ "step": "complete",   "data": { "session_id": "..." } }
```

---

## Pipeline Detail

### 1. Voice → Transcript

OpenAI Whisper (`whisper-1`) with an emergency-tuned prompt for clinical accuracy.

### 2. Patient Extraction (GPT-4o)

Structured JSON extraction of: age, sex, symptoms, onset, pain scale, consciousness, breathing, bleeding, trauma, medications, allergies, pre-existing conditions.

### 3. RAG — Clinical Guideline Retrieval

ChromaDB vector store, pre-loaded with:

- ESI Triage Guidelines (Levels 1–5)
- Medical Red Flag Symptom Reference

Returns the most relevant clinical context chunks for the current case.

### 4. Severity Engine (ESI 1–5)

Rule-based scoring engine aligned with the Emergency Severity Index:

- Level 1: Immediate — life-threatening
- Level 2: Emergent — high risk
- Level 3: Urgent — stable, multiple resources
- Level 4: Less-Urgent — one resource
- Level 5: Non-Urgent — no resources

### 5. Hospital Matching

Multi-factor scoring:

- Specialty match (40 pts)
- Trauma level capability (15 pts)
- Bed availability (15 pts)
- ICU beds (15 pts)
- Distance penalty (-10 pts/km)
- Wait time penalty (-5 pts/10min)
- Load balancing bonus (5 pts)

### 6. ETA Estimation

Google Maps Distance Matrix API if `GOOGLE_MAPS_API_KEY` is set.
Falls back to haversine distance ÷ 60 km/h + 2 min dispatch overhead.

### 7. ER Handoff Summary

Final GPT-4o call generates a structured clinical intake note ready for ER staff.

---

## Demo Scenarios

The frontend includes 4 built-in demo scenarios:

- **Cardiac (58M)** — crushing chest pain, diaphoresis → ESI Level 1
- **Stroke (72F)** — FAST-positive stroke → ESI Level 1/2
- **Trauma (34M)** — high-energy MVC → ESI Level 2
- **Pediatric Anaphylaxis (4F)** — bee sting + airway → ESI Level 1

---

## Environment Variables

| Variable                  | Required | Default     | Description                               |
| ------------------------- | -------- | ----------- | ----------------------------------------- |
| `OPENAI_API_KEY`          | ✅       | —           | OpenAI API key                            |
| `GOOGLE_MAPS_API_KEY`     | ➖       | `""`        | Enables real ETA; falls back to simulated |
| `MODEL_EXTRACTION`        | ➖       | `gpt-4o`    | Model for patient extraction              |
| `MODEL_SUMMARY`           | ➖       | `gpt-4o`    | Model for ER summary                      |
| `WHISPER_MODEL`           | ➖       | `whisper-1` | Whisper model version                     |
| `AVG_AMBULANCE_SPEED_KMH` | ➖       | `60.0`      | Simulated ambulance speed                 |

---

## What Makes This Win a Hackathon

- **Not a chatbot** — a fully autonomous multi-step AI agent pipeline
- **Voice-first** — real microphone input through Whisper
- **Real-time WebSocket streaming** — every step updates the UI live
- **Clinical credibility** — ESI scoring, red flag detection, specialty matching
- **Operational impact** — solves real hospital routing and triage delay problems
- **Clean architecture** — easily extendable to HL7 FHIR, hospital EHR systems
