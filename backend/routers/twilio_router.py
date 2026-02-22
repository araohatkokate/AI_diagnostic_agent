"""
Twilio Voice Agent Router
=========================
Handles inbound phone calls and drives a multi-turn conversation that
ultimately runs the full triage pipeline and reads results back to the caller.

Webhook endpoints (configure in Twilio console):
  Voice URL (POST)  →  {PUBLIC_BASE_URL}/api/call/incoming
  Gather action     →  {PUBLIC_BASE_URL}/api/call/gather/{call_sid}
  Results redirect  →  {PUBLIC_BASE_URL}/api/call/results/{call_sid}

Environment variables needed (.env):
  TWILIO_ACCOUNT_SID=ACxxxxx
  TWILIO_AUTH_TOKEN=xxxxxxxx
  TWILIO_PHONE_NUMBER=+15551234567
  PUBLIC_BASE_URL=https://your-ngrok-url.ngrok.io   # or your prod domain
"""
from __future__ import annotations

import asyncio
import uuid
import datetime
import traceback

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import PlainTextResponse

from twilio.twiml.voice_response import VoiceResponse, Gather

from config import settings
from agents.call_conversation_agent import (
    create_session,
    get_session,
    delete_session,
    process_turn,
    build_results_speech,
)
from agents.extraction_agent import extract_patient_profile
from agents.triage_agent import compute_triage
from agents.hospital_agent import recommend_hospitals
from agents.eta_agent import estimate_eta
from agents.summary_agent import generate_er_summary
from rag.knowledge_base import retrieve_guidelines
from db.patient_db import save_record
from models.schemas import PatientRecord


router = APIRouter(prefix="/api/call", tags=["phone-call"])

# ── Voices ────────────────────────────────────────────────────────────────────
VOICE = "Polly.Joanna"          # AWS Polly via Twilio — clear & natural


# ── TwiML helpers ─────────────────────────────────────────────────────────────

def _twiml_response(xml: str) -> Response:
    return Response(content=xml, media_type="application/xml")


def _gather_twiml(prompt: str, action_url: str, timeout: int = 5) -> str:
    """Return TwiML that speaks `prompt` then listens for speech."""
    vr = VoiceResponse()
    gather = Gather(
        input="speech",
        action=action_url,
        method="POST",
        speech_timeout="auto",
        timeout=timeout,
        language="en-US",
    )
    gather.say(prompt, voice=VOICE)
    vr.append(gather)
    # If caller says nothing, repeat the prompt once then hang up
    vr.say("I didn't hear anything. Please call back when you're ready.", voice=VOICE)
    vr.hangup()
    return str(vr)


def _say_and_redirect(prompt: str, redirect_url: str) -> str:
    """Return TwiML that says something and immediately redirects."""
    vr = VoiceResponse()
    vr.say(prompt, voice=VOICE)
    vr.redirect(redirect_url, method="GET")
    return str(vr)


def _say_and_hangup(prompt: str) -> str:
    vr = VoiceResponse()
    vr.say(prompt, voice=VOICE)
    vr.hangup()
    return str(vr)


# ── Background pipeline ───────────────────────────────────────────────────────

async def _run_pipeline_for_call(call_sid: str, transcript: str) -> None:
    """
    Run the full triage pipeline for a phone call.
    Stores the result dict on the CallSession so the results endpoint can read it.
    Also persists a PatientRecord to the database.
    """
    session = get_session(call_sid)
    if not session:
        return

    try:
        sid = session.session_id or str(uuid.uuid4())
        session.session_id = sid

        patient = await extract_patient_profile(transcript)

        query = f"{patient.chief_complaint or ''} {' '.join(patient.symptoms or [])}"
        guideline_excerpt = retrieve_guidelines(query.strip() or "emergency triage")

        triage = compute_triage(patient, guideline_excerpt)
        recommendations = recommend_hospitals(triage, origin_lat=40.7128, origin_lng=-74.0059, top_k=2)

        if recommendations:
            top = recommendations[0].hospital
            eta = await estimate_eta(top.id, top.name, top.lat, top.lng, 40.7128, -74.0059)
            recommendations[0].eta_minutes = eta.eta_minutes

        er_summary = None
        if recommendations:
            er_summary = await generate_er_summary(patient, triage, recommendations[0])

        result = {
            "session_id": sid,
            "transcript": transcript,
            "patient": patient.model_dump(),
            "triage": triage.model_dump(),
            "hospitals": [r.model_dump() for r in recommendations],
            "er_summary": er_summary.model_dump() if er_summary else None,
        }

        # Save to patient DB
        record = PatientRecord(
            session_id=sid,
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
            transcript=transcript,
            patient=patient,
            triage=triage,
            top_hospital=recommendations[0] if recommendations else None,
            er_summary=er_summary,
            source="phone_call",
            caller_phone=session.caller_phone,
        )
        save_record(record)

        # Store result on session so the results endpoint can read it
        session.pipeline_result = result
        session.state = "done"

    except Exception:
        tb = traceback.format_exc()
        print(f"❌ Call pipeline error [{call_sid}]:\n{tb}", flush=True)
        if session:
            session.pipeline_result = {"error": "Pipeline failed. Please try again."}
            session.state = "done"


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/incoming")
async def call_incoming(
    CallSid: str = Form(...),
    From: str = Form(default="unknown"),
):
    """
    Twilio calls this when the phone rings.
    Greet the caller and start the first speech gather.
    """
    session = create_session(call_sid=CallSid, caller_phone=From)
    print(f"📞 Incoming call  sid={CallSid}  from={From}", flush=True)

    action = f"{settings.public_base_url}/api/call/gather/{CallSid}"
    xml = _gather_twiml(
        prompt=(
            "Welcome to the A I Emergency Triage System. "
            "I'm your emergency dispatcher. "
            "Please describe the patient's emergency now."
        ),
        action_url=action,
        timeout=8,
    )
    return _twiml_response(xml)


@router.post("/gather/{call_sid}")
async def call_gather(
    call_sid: str,
    SpeechResult: str = Form(default=""),
    Confidence: str = Form(default="0"),
):
    """
    Twilio posts here after each speech input from the caller.
    The conversation agent decides whether to ask a follow-up or trigger triage.
    """
    session = get_session(call_sid)
    if not session:
        # Session expired — apologise and hang up
        xml = _say_and_hangup(
            "I'm sorry, your session has expired. Please call back."
        )
        return _twiml_response(xml)

    speech = SpeechResult.strip()
    if not speech:
        action = f"{settings.public_base_url}/api/call/gather/{call_sid}"
        xml = _gather_twiml(
            "Sorry, I didn't catch that. Could you please repeat?",
            action_url=action,
        )
        return _twiml_response(xml)

    print(f"🗣  [{call_sid}] Caller: {speech}", flush=True)

    # Check for "goodbye"
    if any(w in speech.lower() for w in ("goodbye", "bye", "hang up", "end call")):
        delete_session(call_sid)
        xml = _say_and_hangup("Thank you for calling. Stay safe. Goodbye.")
        return _twiml_response(xml)

    # Check if caller wants to repeat results
    if session.state == "done" and any(w in speech.lower() for w in ("repeat", "again", "say again")):
        if session.pipeline_result and "error" not in session.pipeline_result:
            results_speech = build_results_speech(session.pipeline_result)
        else:
            results_speech = "No results are available. Please call back."
        action = f"{settings.public_base_url}/api/call/gather/{call_sid}"
        xml = _gather_twiml(
            results_speech + " To hear this again say repeat. To end the call say goodbye.",
            action_url=action,
        )
        return _twiml_response(xml)

    # Normal conversation turn
    reply, triage_ready = await process_turn(call_sid, speech)
    print(f"🤖  [{call_sid}] Agent: {reply}  triage_ready={triage_ready}", flush=True)

    if triage_ready:
        # Fire off the pipeline in the background
        asyncio.create_task(_run_pipeline_for_call(call_sid, session.transcript_accumulator))
        # Tell caller to hold and redirect to a polling endpoint
        results_url = f"{settings.public_base_url}/api/call/results/{call_sid}"
        xml = _say_and_redirect(reply, results_url)
        return _twiml_response(xml)

    # Still collecting — ask another question
    action = f"{settings.public_base_url}/api/call/gather/{call_sid}"
    xml = _gather_twiml(reply, action_url=action)
    return _twiml_response(xml)


@router.get("/results/{call_sid}")
async def call_results(call_sid: str):
    """
    Twilio redirects here after the 'please hold' message.
    Polls the session for pipeline completion (via short Pause + Redirect loop).
    Once done, speaks the triage results back to the caller.
    """
    session = get_session(call_sid)
    if not session:
        xml = _say_and_hangup("Your call session was not found. Please call back.")
        return _twiml_response(xml)

    if session.state != "done":
        # Not ready yet — wait 3 seconds and try again (Twilio will re-hit this endpoint)
        vr = VoiceResponse()
        vr.pause(length=3)
        vr.redirect(f"{settings.public_base_url}/api/call/results/{call_sid}", method="GET")
        return _twiml_response(str(vr))

    result = session.pipeline_result or {}

    if "error" in result:
        xml = _say_and_hangup(
            "I'm sorry, triage assessment failed due to a technical issue. "
            "Please call emergency services directly. Goodbye."
        )
        delete_session(call_sid)
        return _twiml_response(xml)

    results_speech = build_results_speech(result)
    action = f"{settings.public_base_url}/api/call/gather/{call_sid}"
    xml = _gather_twiml(
        results_speech,
        action_url=action,
        timeout=8,
    )
    return _twiml_response(xml)


# ── Admin / debug endpoints ────────────────────────────────────────────────────

@router.get("/sessions")
async def list_call_sessions():
    """Debug: list all active call sessions."""
    from agents.call_conversation_agent import _sessions
    return {
        "count": len(_sessions),
        "sessions": [
            {
                "call_sid": s.call_sid,
                "caller_phone": s.caller_phone,
                "state": s.state,
                "turns": len([m for m in s.messages if m.role == "user"]),
            }
            for s in _sessions.values()
        ],
    }
