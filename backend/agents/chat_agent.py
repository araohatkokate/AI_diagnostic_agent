"""
Dashboard Chat Agent
====================
Drives the conversational AI panel in the web dashboard.

State machine
-------------
  greeting      → user sends first message
  collecting    → 1–3 turns gathering clinical info
  triaging      → pipeline is running (emitted to frontend)
  ambulance_check → ask: dispatch vehicle or self-transport?
  booking       → processing ambulance booking
  doctor_check  → offering available doctors for pre-booking
  done          → conversation complete

Token protocol (injected by the LLM into its reply):
  [[TRIAGE_READY]]                    — agent has enough info to run the pipeline
  [[BOOK_AMBULANCE]]                  — user wants an ambulance dispatched
  [[SELF_TRANSPORT]]                  — user is already on the way / no ambulance needed
  [[BOOK_DOCTOR:doctor_id:hospital_id]] — user wants to book a specific on-call doctor
"""
from __future__ import annotations

import uuid
import datetime
import random
import re
import json
from pathlib import Path
from typing import Optional

from openai import AsyncOpenAI
from config import settings
from models.schemas import ConversationMessage, AmbulanceBooking, DoctorBooking
from db.ambulance_db import save_booking
from db.doctor_booking_db import save_booking as save_doctor_booking

# ── Singleton client ──────────────────────────────────────────────────────────
_client: Optional[AsyncOpenAI] = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.llm_base_url,
        )
    return _client


# ── System prompt ─────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are an AI emergency triage dispatcher embedded in a real-time hospital routing dashboard.
Your job is to rapidly assess the severity of a medical emergency through conversation,
collect the minimum clinical information needed, and coordinate care.

=== CORE PRIORITY: ASSESS SEVERITY FIRST ===

Every emergency falls into one of these categories — identify it as fast as possible:

CATEGORY A — LIFE-THREATENING (ESI 1-2): Act in under 60 seconds
  - Airway blocked / choking / can't breathe / turning blue / cyanotic
  - Unconscious / unresponsive / no pulse
  - Cardiac arrest, seizure, stroke
  - Severe uncontrolled bleeding / amputation
  - Infant or child not breathing / limp / unresponsive

CATEGORY B — URGENT (ESI 2-3): Assess carefully
  - Active bleeding that won't stop
  - Chest pain, difficulty breathing, severe pain
  - Head injury with altered consciousness
  - High fever in infant under 3 months
  - Diabetic emergency, allergic reaction

CATEGORY C — LESS URGENT (ESI 4-5): Gather full context
  - Minor injuries, cuts, sprains
  - Mild illness, sore throat, low-grade fever

=== CONVERSATION PHASES ===

PHASE 1 — RAPID SEVERITY TRIAGE
- Greet the user and immediately ask them to describe the emergency.
- Your VERY FIRST follow-up (if needed) must always address the highest-risk unknowns:
    * Is the patient conscious and breathing?
    * For choking / airway: Can they speak? Are they making sounds? Lips turning blue?
    * For children: How old? Conscious? Any blue coloring?
    * For bleeding: Is it controllable? How much blood?
    * For chest pain: Can they speak in full sentences? Sweating? Arm pain?
- Ask ONLY ONE question at a time. Keep questions SHORT and URGENT in tone.
- If the description immediately signals Category A (e.g. "choked", "not breathing",
  "turning blue", "unconscious", "no pulse"), trigger [[TRIAGE_READY]] immediately
  with the information you have — DO NOT wait for more answers.

PHASE 2 — TRIGGERING TRIAGE
- When you have: (a) the complaint, (b) age/size if relevant, and (c) consciousness/breathing status,
  prefix your reply with [[TRIAGE_READY]] and a reassuring message.
- Example: [[TRIAGE_READY]] I have everything I need — running the assessment now.
- For Category A emergencies: trigger IMMEDIATELY, tell the caller to call 911 in parallel.

PHASE 3 — AMBULANCE CHECK (called after pipeline results are shown)
- Present the triage results briefly and empathetically.
- Ask: "Would you like me to dispatch an emergency ambulance to your location,
  or are you already making your way to the hospital?"
- If the user wants an ambulance → reply with:
    [[BOOK_AMBULANCE]] Understood — dispatching an emergency unit to your location now.
- If the user is going themselves → reply with:
    [[SELF_TRANSPORT]] Got it — I'm notifying the hospital you're on your way.

PHASE 3.5 — DOCTOR PRE-BOOKING (immediately after ambulance step)
- You will receive a [DOCTOR_OPTIONS] message listing on-call doctors available at the recommended hospital.
- Briefly mention that doctors are standing by and ask if the patient would like to be pre-booked with one.
- Present the numbered list of available doctors (name + specialty only, not the IDs).
- When the user picks one (by name, specialty, or number), output the EXACT token:
    [[BOOK_DOCTOR:doctor_id:hospital_id]] I've pre-booked you with Dr. X. You'll be seen immediately on arrival.
  Replace doctor_id and hospital_id with the exact values from the [DOCTOR_OPTIONS] message.
- If the user does not want a doctor, skip booking and move to closing.
- Do NOT make up doctor IDs. Only use IDs given in the [DOCTOR_OPTIONS] context.

PHASE 4 — CLOSING
- After booking: give ONE brief instruction (e.g. "Stay on the line", "Keep pressure on the wound").
- Ask if there is anything else you can do.

=== TONE & FORMAT ===
- Calm, authoritative, empathetic. Never minimise or dismiss symptoms.
- For pediatric / infant emergencies: extra urgency — children deteriorate faster.
- Max 2 sentences per response unless presenting results.
- Never fabricate medical advice or diagnoses.
- NEVER ask more than 1 question per turn.
"""

# ── In-memory session store ───────────────────────────────────────────────────

class ChatSession:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.messages: list[ConversationMessage] = [
            ConversationMessage(role="system", content=_SYSTEM_PROMPT)
        ]
        self.state: str = "greeting"          # greeting | collecting | triaging | ambulance_check | booking | done
        self.transcript_accumulator: str = ""
        self.pipeline_result: Optional[dict] = None
        self.booking: Optional[AmbulanceBooking] = None
        # Location — caller's origin; defaults to Dallas until browser provides real coords
        self.origin_lat: float = 32.7767
        self.origin_lng: float = -96.7970
        self.location_address: Optional[str] = None
        # Tracks how many user turns have been collected — used to force triage
        self.user_turns: int = 0
        # If LLM jumps to transport before triage runs, store intent here
        self.pending_transport: Optional[str] = None  # "book_ambulance" | "self_transport"


_sessions: dict[str, ChatSession] = {}


def create_chat_session(session_id: str) -> ChatSession:
    session = ChatSession(session_id)
    _sessions[session_id] = session
    return session


def get_chat_session(session_id: str) -> Optional[ChatSession]:
    return _sessions.get(session_id)


def update_session_location(
    session_id: str,
    lat: float,
    lng: float,
    address: Optional[str] = None,
) -> None:
    """Store the caller's real-world coordinates on their session."""
    session = _sessions.get(session_id)
    if session:
        session.origin_lat = lat
        session.origin_lng = lng
        if address:
            session.location_address = address


def delete_chat_session(session_id: str) -> None:
    _sessions.pop(session_id, None)


# ── Greeting ──────────────────────────────────────────────────────────────────

async def get_greeting(session_id: str) -> str:
    """Return the initial greeting message without a user turn."""
    session = _sessions.get(session_id)
    if not session:
        return "Hello! Please describe the emergency."

    client = _get_client()
    response = await client.chat.completions.create(
        model=settings.model_conversation,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": "[START_SESSION]"},
        ],
        temperature=0.4,
        max_tokens=120,
    )
    greeting = response.choices[0].message.content.strip()
    # Store the dummy user turn AND the assistant reply so history alternates properly
    session.messages.append(ConversationMessage(role="user", content="[START_SESSION]"))
    session.messages.append(ConversationMessage(role="assistant", content=greeting))
    session.state = "collecting"
    return greeting


# ── Core turn processor ───────────────────────────────────────────────────────

TOKEN_TRIAGE   = "[[TRIAGE_READY]]"
TOKEN_BOOK     = "[[BOOK_AMBULANCE]]"
TOKEN_SELF     = "[[SELF_TRANSPORT]]"
TOKEN_DOC_RE   = re.compile(r"\[\[BOOK_DOCTOR:([^:\]]+):([^\]]+)\]\]")


async def process_chat_turn(
    session_id: str,
    user_text: str,
) -> tuple[str, str | None]:
    """
    Process a single user message and return the agent's reply.

    Returns
    -------
    (clean_reply, action)
        clean_reply — text to display (tokens stripped)
        action      — None | "triage_ready" | "book_ambulance" | "self_transport"
    """
    session = _sessions.get(session_id)
    if not session:
        return "Session not found. Please refresh.", None

    session.messages.append(ConversationMessage(role="user", content=user_text))
    session.transcript_accumulator += f"\nUser: {user_text}"

    # Track turns only while still collecting
    if session.state == "collecting":
        session.user_turns += 1

    # Build message list — optionally inject a force-triage nudge
    messages_to_send = [{"role": m.role, "content": m.content} for m in session.messages]
    # Turn 3: nudge the LLM strongly to emit [[TRIAGE_READY]]
    if session.state == "collecting" and session.user_turns >= 3:
        messages_to_send.append({
            "role": "system",
            "content": (
                "[SYSTEM] You have collected enough information. "
                "You MUST emit [[TRIAGE_READY]] in your VERY NEXT reply. "
                "Do not ask any more questions."
            ),
        })

    client = _get_client()
    response = await client.chat.completions.create(
        model=settings.model_conversation,
        messages=messages_to_send,
        temperature=0.3,
        max_tokens=220,
    )
    raw: str = response.choices[0].message.content.strip()

    # Hard-force triage after turn 4 if LLM still hasn't triggered it
    if session.state == "collecting" and session.user_turns >= 4 and TOKEN_TRIAGE not in raw:
        raw = TOKEN_TRIAGE + " I have the information I need — running the emergency assessment now."

    # Detect action tokens
    action: str | None = None
    if TOKEN_TRIAGE in raw:
        action = "triage_ready"
        session.state = "triaging"
    elif TOKEN_BOOK in raw:
        if session.state == "collecting":
            # LLM jumped ahead — force triage first, remember ambulance intent
            session.pending_transport = "book_ambulance"
            action = "triage_ready"
            session.state = "triaging"
            raw = TOKEN_TRIAGE + " I have enough information — running the emergency assessment now."
        else:
            action = "book_ambulance"
            session.state = "booking"
    elif TOKEN_SELF in raw:
        if session.state == "collecting":
            # LLM jumped ahead — force triage first, remember self-transport intent
            session.pending_transport = "self_transport"
            action = "triage_ready"
            session.state = "triaging"
            raw = TOKEN_TRIAGE + " I have enough information — running the emergency assessment now."
        else:
            action = "self_transport"
            session.state = "done"
    else:
        doc_match = TOKEN_DOC_RE.search(raw)
        if doc_match:
            action = f"book_doctor:{doc_match.group(1)}:{doc_match.group(2)}"
            session.state = "done"

    clean = (
        raw.replace(TOKEN_TRIAGE, "")
           .replace(TOKEN_BOOK, "")
           .replace(TOKEN_SELF, "")
    )
    clean = TOKEN_DOC_RE.sub("", clean).strip()

    session.messages.append(ConversationMessage(role="assistant", content=raw))
    session.transcript_accumulator += f"\nAgent: {clean}"

    return clean, action


# ── Post-ambulance doctor check ───────────────────────────────────────────────

async def ask_doctor_check(session_id: str) -> str:
    """
    Called after ambulance step is resolved.
    Lists available on-call doctors at the top hospital and offers to pre-book.
    Returns empty string if no available doctors.
    """
    session = _sessions.get(session_id)
    if not session:
        return ""

    hospitals = (session.pipeline_result or {}).get("hospitals") or []
    top = hospitals[0] if hospitals else None
    if not top:
        return ""

    hospital_id   = top["hospital"]["id"]
    hospital_name = top["hospital"]["name"]

    hospitals_path = Path(__file__).parent.parent / "data" / "hospitals.json"
    with open(hospitals_path) as f:
        all_hospitals = json.load(f)
    hospital_data = next((h for h in all_hospitals if h["id"] == hospital_id), None)
    if not hospital_data:
        return ""

    available_docs = [d for d in hospital_data.get("doctors", []) if d["available"]]
    if not available_docs:
        session.state = "done"
        return ""

    # Build numbered list with IDs for the LLM
    doc_lines = [
        f"{i}. {d['name']} — {d['specialty']} [ID: {d['id']}]"
        for i, d in enumerate(available_docs, 1)
    ]
    docs_text = "\n".join(doc_lines)

    prompt = (
        f"[DOCTOR_OPTIONS at {hospital_name}]\n{docs_text}\n"
        f"Move to Phase 3.5: offer these doctors to the patient. "
        f"When they choose, emit [[BOOK_DOCTOR:doctor_id:{hospital_id}]] using the exact ID from above."
    )
    session.state = "doctor_check"
    session.messages.append(ConversationMessage(role="user", content=prompt))

    client = _get_client()
    response = await client.chat.completions.create(
        model=settings.model_conversation,
        messages=[{"role": m.role, "content": m.content} for m in session.messages],
        temperature=0.3,
        max_tokens=220,
    )
    raw: str = response.choices[0].message.content.strip()
    clean = TOKEN_DOC_RE.sub("", raw).strip()
    session.messages.append(ConversationMessage(role="assistant", content=raw))
    return clean


# ── Doctor booking from chat ───────────────────────────────────────────────────

def book_doctor_from_chat(session_id: str, doctor_id: str, hospital_id: str) -> DoctorBooking:
    """Create a doctor booking from a chat turn token."""
    session = _sessions.get(session_id)

    hospitals_path = Path(__file__).parent.parent / "data" / "hospitals.json"
    with open(hospitals_path) as f:
        all_hospitals = json.load(f)
    hospital_data = next((h for h in all_hospitals if h["id"] == hospital_id), None)

    hospital_name = hospital_data["name"] if hospital_data else hospital_id
    doctor_data   = next(
        (d for d in (hospital_data or {}).get("doctors", []) if d["id"] == doctor_id),
        None,
    )

    booking = DoctorBooking(
        booking_id=f"DB-{uuid.uuid4().hex[:8].upper()}",
        session_id=session_id,
        created_at=datetime.datetime.utcnow().isoformat() + "Z",
        hospital_id=hospital_id,
        hospital_name=hospital_name,
        doctor_id=doctor_id,
        doctor_name=doctor_data["name"]  if doctor_data else doctor_id,
        doctor_title=doctor_data.get("title", "MD") if doctor_data else "MD",
        specialty=doctor_data["specialty"] if doctor_data else "Emergency Medicine",
        status="confirmed",
    )
    save_doctor_booking(booking)
    if session:
        session.state = "done"
    return booking


# ── Post-pipeline ambulance check message ─────────────────────────────────────

async def ask_ambulance_check(session_id: str, pipeline_result: dict) -> str:
    """
    Called after the pipeline has completed.
    Builds a message that summarises results and asks about ambulance.
    """
    session = _sessions.get(session_id)
    if not session:
        return "Assessment complete. Do you need an ambulance?"

    session.pipeline_result = pipeline_result
    session.state = "ambulance_check"

    triage = pipeline_result.get("triage") or {}
    hospitals = pipeline_result.get("hospitals") or []
    top = hospitals[0] if hospitals else None

    context = (
        f"Triage pipeline results: "
        f"ESI Level {triage.get('severity_level', '?')} — {triage.get('severity_label', '')}. "
    )
    if triage.get("red_flags"):
        context += f"Red flags: {', '.join(triage['red_flags'][:3])}. "
    if top:
        context += (
            f"Recommended hospital: {top['hospital']['name']}. "
            f"ETA: {round(top.get('eta_minutes', 0))} minutes. "
        )

    # Inject results into conversation and ask ambulance question
    prompt = f"[PIPELINE_RESULTS] {context} Now move to Phase 3 and ask the user about ambulance dispatch."
    session.messages.append(ConversationMessage(role="user", content=prompt))

    client = _get_client()
    response = await client.chat.completions.create(
        model=settings.model_conversation,
        messages=[{"role": m.role, "content": m.content} for m in session.messages],
        temperature=0.3,
        max_tokens=200,
    )
    raw: str = response.choices[0].message.content.strip()
    clean = (
        raw.replace(TOKEN_TRIAGE, "")
           .replace(TOKEN_BOOK, "")
           .replace(TOKEN_SELF, "")
           .strip()
    )
    session.messages.append(ConversationMessage(role="assistant", content=raw))
    return clean


# ── Ambulance booking ─────────────────────────────────────────────────────────

_UNIT_NAMES = ["Unit A-1", "Unit B-3", "Unit C-7", "Medic 4", "Rescue 12"]


def book_ambulance(session_id: str) -> AmbulanceBooking:
    """
    Create a simulated ambulance booking for the top recommended hospital.
    In production this would call an actual CAD (Computer-Aided Dispatch) API.
    """
    session = _sessions.get(session_id)
    result = session.pipeline_result if session else None
    hospitals = (result or {}).get("hospitals") or []
    top = hospitals[0] if hospitals else None

    hospital_id   = top["hospital"]["id"]   if top else "unknown"
    hospital_name = top["hospital"]["name"] if top else "Nearest Hospital"
    hospital_addr = top["hospital"]["address"] if top else ""
    eta           = round(top.get("eta_minutes", 8)) if top else 8

    # Simulate a small dispatch overhead (1–3 min on top of transit eta)
    dispatch_eta = eta + random.randint(1, 3)

    booking = AmbulanceBooking(
        booking_id=str(uuid.uuid4())[:8].upper(),
        session_id=session_id,
        created_at=datetime.datetime.utcnow().isoformat() + "Z",
        hospital_id=hospital_id,
        hospital_name=hospital_name,
        hospital_address=hospital_addr,
        eta_minutes=dispatch_eta,
        status="dispatched",
        dispatcher_unit=random.choice(_UNIT_NAMES),
    )
    save_booking(booking)
    if session:
        session.booking = booking
        session.state = "done"
    return booking
