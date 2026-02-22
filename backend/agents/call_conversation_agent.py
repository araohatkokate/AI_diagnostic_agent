"""
Phone Call Conversation Agent
==============================
Manages multi-turn dialogue for inbound Twilio calls.

Flow
----
1. Caller describes the emergency (free-form speech).
2. GPT-4o either asks one targeted follow-up or decides it has enough info.
3. When ready, it prepends [[TRIAGE_READY]] to its response so the router
   knows to kick off the triage pipeline.
4. After the pipeline completes, build_results_speech() formats the outcome
   as short, TTS-friendly text the caller hears back.

Session storage is an in-memory dict (call_sid → CallSession).
In production you would replace this with Redis.
"""
from __future__ import annotations

import asyncio
from typing import Optional

from openai import AsyncOpenAI
from config import settings
from models.schemas import CallSession, ConversationMessage

# ── In-memory session store ───────────────────────────────────────────────────
_sessions: dict[str, CallSession] = {}

# Singleton OpenAI client (reuse connection pool)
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
You are an AI emergency triage dispatcher handling an urgent phone call.
Your responses will be spoken aloud via text-to-speech, so keep them SHORT and CLEAR.

OBJECTIVE
---------
Gather enough information to perform a medical triage assessment.
You need at minimum: the chief complaint and key symptoms.
Age, consciousness, and breathing status are also very helpful.

RULES
-----
1. Ask only ONE question per turn. Max 2 sentences per response.
2. Do NOT ask about the caller's location — we handle that separately.
3. Keep a calm, professional tone. Do not volunteer medical advice yet.
4. If the caller's very first message already contains sufficient detail
   (e.g. age + symptoms + situation), you do NOT need to ask follow-ups.
5. After 1 to 3 turns of gathering, you should have enough.
   When you have enough information, start your response with the exact token:
       [[TRIAGE_READY]]
   followed by a brief verbal acknowledgment, e.g.:
       [[TRIAGE_READY]] Thank you, I have the information I need. Please hold while I assess the situation.
6. If the caller says something like "goodbye" or "hang up", respond normally
   and do NOT output [[TRIAGE_READY]].
"""


# ── Session helpers ───────────────────────────────────────────────────────────

def create_session(call_sid: str, caller_phone: str = "unknown") -> CallSession:
    session = CallSession(
        call_sid=call_sid,
        caller_phone=caller_phone,
        messages=[ConversationMessage(role="system", content=_SYSTEM_PROMPT)],
    )
    _sessions[call_sid] = session
    return session


def get_session(call_sid: str) -> Optional[CallSession]:
    return _sessions.get(call_sid)


def delete_session(call_sid: str) -> None:
    _sessions.pop(call_sid, None)


# ── Core conversation turn ────────────────────────────────────────────────────

async def process_turn(call_sid: str, caller_speech: str) -> tuple[str, bool]:
    """
    Feed the caller's speech into the conversation and get the agent's next reply.

    Returns
    -------
    (reply_text, triage_ready)
        reply_text   — what to say back to the caller (TTS-safe, [[TRIAGE_READY]] stripped)
        triage_ready — True if the agent decided it has enough info to triage
    """
    session = _sessions.get(call_sid)
    if not session:
        return "I'm sorry, your session was lost. Please call back.", False

    # Append caller's turn
    session.messages.append(ConversationMessage(role="user", content=caller_speech))
    session.transcript_accumulator += f"\nCaller: {caller_speech}"

    # Call GPT-4o
    client = _get_client()
    response = await client.chat.completions.create(
        model=settings.model_conversation,
        messages=[{"role": m.role, "content": m.content} for m in session.messages],
        temperature=0.3,
        max_tokens=200,
    )

    raw_reply: str = response.choices[0].message.content.strip()

    # Detect triage trigger
    triage_ready = "[[TRIAGE_READY]]" in raw_reply
    clean_reply = raw_reply.replace("[[TRIAGE_READY]]", "").strip()

    # Append assistant turn
    session.messages.append(ConversationMessage(role="assistant", content=raw_reply))
    session.transcript_accumulator += f"\nAgent: {clean_reply}"

    if triage_ready:
        session.state = "triaging"

    return clean_reply, triage_ready


# ── Results speech builder ────────────────────────────────────────────────────

def build_results_speech(pipeline_result: dict) -> str:
    """
    Convert the triage pipeline result dict into a short verbal summary
    the caller will hear once the pipeline has completed.
    """
    lines: list[str] = []

    triage = pipeline_result.get("triage") or {}
    severity_level = triage.get("severity_level", "unknown")
    severity_label = triage.get("severity_label", "")
    red_flags: list[str] = triage.get("red_flags") or []

    hospitals = pipeline_result.get("hospitals") or []
    top_rec = hospitals[0] if hospitals else None
    hospital_name = top_rec["hospital"]["name"] if top_rec else None
    eta = round(top_rec.get("eta_minutes", 0)) if top_rec else None
    match_reason = top_rec.get("match_reason", "") if top_rec else ""

    summary = pipeline_result.get("er_summary") or {}
    severity_stmt = summary.get("severity_statement", "")

    # Build speech
    lines.append("Triage assessment complete.")

    if severity_level and severity_label:
        lines.append(
            f"The patient is classified as E S I Level {severity_level}, {severity_label}. "
            f"{severity_stmt}"
        )

    if red_flags:
        flags_text = ", ".join(red_flags[:3])
        lines.append(f"Critical findings: {flags_text}.")

    if hospital_name and eta is not None:
        lines.append(
            f"Recommended hospital: {hospital_name}. Estimated arrival time: {eta} minutes."
        )
        if match_reason:
            lines.append(f"Reason: {match_reason}.")

    lines.append(
        "The full triage record has been saved to the dashboard. "
        "To hear this again, say repeat. To end the call, say goodbye."
    )

    return " ".join(lines)
