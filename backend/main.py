"""
AI Emergency Triage & Hospital Routing Agent — FastAPI Backend
=============================================================
Endpoints:
  POST /api/triage/voice      — Upload audio → full pipeline → JSON response
  POST /api/triage/text       — Send plain text → full pipeline → JSON response
  WS   /ws/{session_id}       — WebSocket for real-time step-by-step streaming
  GET  /api/hospitals         — List all hospitals (with live scoring)
  GET  /health                — Health check
"""
from __future__ import annotations
import uuid
import json
import asyncio
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from config import settings
from models.schemas import PipelineState, WebSocketEvent, PatientRecord
from db.patient_db import save_record, get_all_records, get_record, delete_record
from db.ambulance_db import save_booking, get_all_bookings, get_booking, update_booking_status
from db.doctor_booking_db import (
    save_booking as save_doctor_booking,
    get_booking as get_doctor_booking,
    get_all_bookings as get_all_doctor_bookings,
    update_booking_status as update_doctor_booking_status,
)
from models.schemas import DoctorBooking
from voice.transcriber import transcribe_audio
from agents.extraction_agent import extract_patient_profile
from agents.triage_agent import compute_triage
from agents.hospital_agent import recommend_hospitals
from agents.eta_agent import estimate_eta
from agents.summary_agent import generate_er_summary
from rag.knowledge_base import retrieve_guidelines
from routers.twilio_router import router as twilio_router
from agents.chat_agent import (
    create_chat_session, get_chat_session, delete_chat_session,
    get_greeting, process_chat_turn, ask_ambulance_check, book_ambulance,
    update_session_location, ask_doctor_check, book_doctor_from_chat,
)


# ─── WebSocket Connection Manager ────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active: dict[str, WebSocket] = {}

    async def connect(self, session_id: str, ws: WebSocket):
        await ws.accept()
        self.active[session_id] = ws

    def disconnect(self, session_id: str):
        self.active.pop(session_id, None)

    async def send(self, session_id: str, event: WebSocketEvent):
        ws = self.active.get(session_id)
        if ws:
            try:
                await ws.send_text(event.model_dump_json())
            except Exception:
                pass


manager = ConnectionManager()


# ─── App Lifespan ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Pre-warm the RAG collection on startup
    try:
        from rag.knowledge_base import _get_collection
        _get_collection()
        print("✅ RAG knowledge base ready")
    except Exception as e:
        print(f"⚠️  RAG init warning: {e}")
    yield


# ─── FastAPI App ──────────────────────────────────────────────────────────────

app = FastAPI(
    title="AI Emergency Triage & Hospital Routing Agent",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(twilio_router)


# ─── Pipeline Orchestrator ────────────────────────────────────────────────────

async def run_pipeline(
    transcript: str,
    session_id: str,
    origin_lat: float = 40.7128,
    origin_lng: float = -74.0059,
) -> PipelineState:
    """
    Full agentic pipeline:
      transcript → patient extraction → RAG → triage → hospitals → ETA → summary
    Emits WebSocket events at each step so the UI updates in real-time.
    """
    state = PipelineState(session_id=session_id, transcript=transcript)

    async def emit(step: str, data: dict):
        event = WebSocketEvent(step=step, data=data, session_id=session_id)
        await manager.send(session_id, event)

    try:
        # 1. Transcript confirmed
        await emit("transcript", {"transcript": transcript})
        await asyncio.sleep(0.05)

        # 2. Patient extraction
        await emit("status", {"message": "Extracting patient profile…"})
        patient = await extract_patient_profile(transcript)
        state.patient = patient
        await emit("patient", patient.model_dump())
        await asyncio.sleep(0.05)

        # 3. RAG — retrieve relevant triage guidelines
        await emit("status", {"message": "Retrieving clinical guidelines…"})
        query = f"{patient.chief_complaint or ''} {' '.join(patient.symptoms or [])}"
        guideline_excerpt = retrieve_guidelines(query.strip() or "emergency triage")

        # 4. Triage scoring
        await emit("status", {"message": "Computing triage severity…"})
        triage = compute_triage(patient, guideline_excerpt)
        state.triage = triage
        await emit("triage", triage.model_dump())
        await asyncio.sleep(0.05)

        # 5. Hospital recommendation
        await emit("status", {"message": "Matching hospitals…"})
        recommendations = recommend_hospitals(triage, origin_lat, origin_lng, top_k=2)
        state.hospitals = recommendations
        hospitals_data = [r.model_dump() for r in recommendations]
        await emit("hospitals", {"recommendations": hospitals_data})
        await asyncio.sleep(0.05)

        # 6. Detailed ETA (refined for top hospital)
        if recommendations:
            await emit("status", {"message": "Calculating ETA…"})
            top = recommendations[0].hospital
            eta = await estimate_eta(
                top.id, top.name, top.lat, top.lng, origin_lat, origin_lng
            )
            # Update ETA in recommendations
            recommendations[0].eta_minutes = eta.eta_minutes
            await emit("eta", eta.model_dump())

        # 7. ER Summary
        await emit("status", {"message": "Generating ER handoff summary…"})
        if recommendations:
            summary = await generate_er_summary(patient, triage, recommendations[0])
            state.er_summary = summary
            await emit("summary", summary.model_dump())

        await emit("complete", {"session_id": session_id})

        # ── Persist to patient DB ─────────────────────────────────────────
        try:
            record = PatientRecord(
                session_id=session_id,
                created_at=__import__('datetime').datetime.utcnow().isoformat() + "Z",
                transcript=transcript,
                patient=state.patient,
                triage=state.triage,
                top_hospital=state.hospitals[0] if state.hospitals else None,
                er_summary=state.er_summary,
                origin_lat=origin_lat,
                origin_lng=origin_lng,
            )
            save_record(record)
        except Exception as db_exc:
            print(f"⚠️  Patient DB save failed: {db_exc}", flush=True)

    except Exception as exc:
        tb = traceback.format_exc()
        print(f"\n❌ PIPELINE ERROR [{session_id}]:\n{tb}", flush=True)
        state.error = str(exc)
        await emit("error", {"message": str(exc), "traceback": tb})

    return state


# ─── REST Endpoints ───────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "service": "AI Emergency Triage Agent"}


# ─── Patient DB Endpoints ────────────────────────────────────────────────────

@app.get("/api/patients")
async def list_patients():
    """Return all stored patient triage records, newest first."""
    records = get_all_records()
    return {"count": len(records), "patients": [r.model_dump() for r in records]}


@app.get("/api/patients/{session_id}")
async def get_patient(session_id: str):
    """Return a single patient record by session_id."""
    record = get_record(session_id)
    if not record:
        raise HTTPException(status_code=404, detail="Patient record not found")
    return record.model_dump()


@app.delete("/api/patients/{session_id}")
async def delete_patient(session_id: str):
    """Delete a patient record by session_id."""
    found = delete_record(session_id)
    if not found:
        raise HTTPException(status_code=404, detail="Patient record not found")
    return {"deleted": session_id}


@app.get("/api/hospitals")
async def list_hospitals():
    import json
    with open(settings.hospitals_path) as f:
        hospitals = json.load(f)
    return {"hospitals": hospitals}


class TextTriageRequest(BaseModel):
    transcript: str
    session_id: str | None = None
    origin_lat: float = 40.7128
    origin_lng: float = -74.0059


@app.post("/api/chat/transcribe")
async def chat_transcribe(audio: UploadFile = File(...)):
    """
    Transcribe browser mic audio via ElevenLabs Scribe for the voice chat feature.
    Returns { "text": "..." }
    """
    try:
        audio_bytes = await audio.read()
        transcript = await transcribe_audio(audio_bytes, audio.filename or "audio.webm")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Transcription failed: {e}")
    return {"text": transcript}


class TTSRequest(BaseModel):
    text: str


@app.post("/api/chat/tts")
async def chat_tts(req: TTSRequest):
    """Convert agent text to speech using ElevenLabs. Returns MP3 audio."""
    from voice.tts import synthesize
    from fastapi.responses import Response as FastAPIResponse
    try:
        audio_bytes = await synthesize(req.text)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"TTS failed: {e}")
    return FastAPIResponse(content=audio_bytes, media_type="audio/mpeg")



async def triage_from_text(req: TextTriageRequest):
    """Process a text transcript through the full pipeline (synchronous response)."""
    session_id = req.session_id or str(uuid.uuid4())
    state = await run_pipeline(req.transcript, session_id, req.origin_lat, req.origin_lng)
    if state.error:
        raise HTTPException(status_code=500, detail=state.error)
    return state.model_dump()


@app.post("/api/triage/voice")
async def triage_from_voice(
    audio: UploadFile = File(...),
    session_id: str | None = None,
    origin_lat: float = 40.7128,
    origin_lng: float = -74.0059,
):
    """
    Upload audio file → Whisper transcription → full pipeline.
    Accepted formats: webm, mp4, wav, m4a, ogg, mp3, flac.
    """
    sid = session_id or str(uuid.uuid4())
    await manager.send(sid, WebSocketEvent(
        step="status", data={"message": "Transcribing audio…"}, session_id=sid
    ))
    try:
        audio_bytes = await audio.read()
        transcript = await transcribe_audio(audio_bytes, audio.filename or "audio.webm")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Transcription failed: {e}")

    state = await run_pipeline(transcript, sid, origin_lat, origin_lng)
    if state.error:
        raise HTTPException(status_code=500, detail=state.error)
    return state.model_dump()


# ─── WebSocket Endpoint ───────────────────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """
    Clients connect here to receive real-time pipeline events.
    The client may optionally send a JSON payload with:
      { "type": "start", "transcript": "...", "origin_lat": 40.7, "origin_lng": -74.0 }
    to kick off the pipeline directly over WS instead of REST.
    """
    await manager.connect(session_id, websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)

            if msg.get("type") == "start_text":
                transcript = msg.get("transcript", "")
                origin_lat = float(msg.get("origin_lat", 40.7128))
                origin_lng = float(msg.get("origin_lng", -74.0059))
                asyncio.create_task(
                    run_pipeline(transcript, session_id, origin_lat, origin_lng)
                )

            elif msg.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))

    except WebSocketDisconnect:
        manager.disconnect(session_id)


# ─── Conversational Chat WebSocket ───────────────────────────────────────────

@app.websocket("/ws/chat/{session_id}")
async def chat_websocket(websocket: WebSocket, session_id: str):
    """
    Full-duplex conversational AI chat endpoint.

    Client → server messages:
      { "type": "start" }                       — open session, receive greeting
      { "type": "message", "text": "..." }      — user turn

    Server → client events:
      { "type": "agent_message",  "text": "..." }
      { "type": "thinking" }                    — pipeline is running
      { "type": "patient",   "data": {...} }
      { "type": "triage",    "data": {...} }
      { "type": "hospitals", "data": [...] }
      { "type": "eta",       "data": {...} }
      { "type": "summary",   "data": {...} }
      { "type": "ambulance_booked", "data": {...} }
      { "type": "self_transport" }
      { "type": "error",     "message": "..." }
    """
    await websocket.accept()
    session = create_chat_session(session_id)

    async def send(payload: dict):
        try:
            await websocket.send_text(json.dumps(payload))
        except Exception:
            pass

    # Helper: run the full triage pipeline and stream events back
    async def run_chat_pipeline(transcript: str):
        try:
            await send({"type": "thinking"})

            patient = await extract_patient_profile(transcript)
            await send({"type": "patient", "data": patient.model_dump()})

            query = f"{patient.chief_complaint or ''} {' '.join(patient.symptoms or [])}"
            guideline_excerpt = retrieve_guidelines(query.strip() or "emergency triage")

            triage = compute_triage(patient, guideline_excerpt)
            await send({"type": "triage", "data": triage.model_dump()})

            origin_lat = session.origin_lat
            origin_lng = session.origin_lng
            recommendations = recommend_hospitals(triage, origin_lat, origin_lng, top_k=2)
            await send({"type": "hospitals", "data": [r.model_dump() for r in recommendations]})

            if recommendations:
                top = recommendations[0].hospital
                eta = await estimate_eta(top.id, top.name, top.lat, top.lng, origin_lat, origin_lng)
                recommendations[0].eta_minutes = eta.eta_minutes
                await send({"type": "eta", "data": eta.model_dump()})

            er_summary = None
            if recommendations:
                er_summary = await generate_er_summary(patient, triage, recommendations[0])
                await send({"type": "summary", "data": er_summary.model_dump()})

            result = {
                "session_id": session_id,
                "transcript": transcript,
                "patient": patient.model_dump(),
                "triage": triage.model_dump(),
                "hospitals": [r.model_dump() for r in recommendations],
                "er_summary": er_summary.model_dump() if er_summary else None,
            }

            # Persist to patient DB
            try:
                record = PatientRecord(
                    session_id=session_id,
                    created_at=__import__('datetime').datetime.utcnow().isoformat() + "Z",
                    transcript=transcript,
                    patient=patient,
                    triage=triage,
                    top_hospital=recommendations[0] if recommendations else None,
                    er_summary=er_summary,
                    source="web",
                )
                save_record(record)
            except Exception as db_exc:
                print(f"⚠️  Patient DB save failed: {db_exc}", flush=True)

            # If the LLM already told us the transport intent (jumped ahead of triage),
            # auto-handle it instead of asking again.
            pending = session.pending_transport
            session.pending_transport = None  # consume it

            if pending == "self_transport":
                await send({"type": "self_transport"})
                doctor_msg = await ask_doctor_check(session_id)
                if doctor_msg:
                    await send({"type": "agent_message", "text": doctor_msg})
            elif pending == "book_ambulance":
                booking = book_ambulance(session_id)
                await send({"type": "ambulance_booked", "data": booking.model_dump()})
                doctor_msg = await ask_doctor_check(session_id)
                if doctor_msg:
                    await send({"type": "agent_message", "text": doctor_msg})
            else:
                # Normal flow — ask about ambulance
                ambulance_msg = await ask_ambulance_check(session_id, result)
                await send({"type": "agent_message", "text": ambulance_msg})

        except Exception as exc:
            tb = traceback.format_exc()
            print(f"\n❌ CHAT PIPELINE ERROR [{session_id}]:\n{tb}", flush=True)
            await send({"type": "error", "message": str(exc)})

    # Send greeting immediately on connect — no client handshake needed
    try:
        greeting = await get_greeting(session_id)
        await send({"type": "agent_message", "text": greeting})
    except Exception as exc:
        await send({"type": "error", "message": f"Greeting failed: {exc}"})

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "location":
                lat = msg.get("lat")
                lng = msg.get("lng")
                address = msg.get("address", "")
                if lat is not None and lng is not None:
                    update_session_location(session_id, float(lat), float(lng), address)
                    await send({"type": "location_ack", "address": address})
                continue

            if msg_type == "message":
                user_text = msg.get("text", "").strip()
                if not user_text:
                    continue

                try:
                    reply, action = await process_chat_turn(session_id, user_text)
                except Exception as exc:
                    tb = traceback.format_exc()
                    print(f"\n❌ CHAT TURN ERROR [{session_id}]:\n{tb}", flush=True)
                    await send({"type": "error", "message": str(exc)})
                    continue

                if action == "triage_ready":
                    # Send the agent's "running assessment" confirmation first
                    await send({"type": "agent_message", "text": reply})
                    # Then run pipeline
                    asyncio.create_task(
                        run_chat_pipeline(session.transcript_accumulator)
                    )

                elif action == "book_ambulance":
                    await send({"type": "agent_message", "text": reply})
                    booking = book_ambulance(session_id)
                    await send({"type": "ambulance_booked", "data": booking.model_dump()})
                    # Offer on-call doctors at the recommended hospital
                    doctor_msg = await ask_doctor_check(session_id)
                    if doctor_msg:
                        await send({"type": "agent_message", "text": doctor_msg})

                elif action == "self_transport":
                    await send({"type": "agent_message", "text": reply})
                    await send({"type": "self_transport"})
                    # Offer on-call doctors even if self-transporting
                    doctor_msg = await ask_doctor_check(session_id)
                    if doctor_msg:
                        await send({"type": "agent_message", "text": doctor_msg})

                elif action and action.startswith("book_doctor:"):
                    await send({"type": "agent_message", "text": reply})
                    _, doctor_id, hospital_id = action.split(":", 2)
                    doc_booking = book_doctor_from_chat(session_id, doctor_id, hospital_id)
                    await send({"type": "doctor_booked", "data": doc_booking.model_dump()})

                else:
                    await send({"type": "agent_message", "text": reply})

            elif msg_type == "ping":
                await send({"type": "pong"})

    except WebSocketDisconnect:
        pass  # client disconnected normally


# ─── Ambulance REST Endpoints ─────────────────────────────────────────────────

@app.get("/api/ambulance/bookings")
async def list_ambulance_bookings():
    bookings = get_all_bookings()
    return {"count": len(bookings), "bookings": [b.model_dump() for b in bookings]}


@app.get("/api/ambulance/bookings/{booking_id}")
async def get_ambulance_booking(booking_id: str):
    b = get_booking(booking_id)
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found")
    return b.model_dump()


@app.patch("/api/ambulance/bookings/{booking_id}/status")
async def update_ambulance_status(booking_id: str, status: str):
    found = update_booking_status(booking_id, status)
    if not found:
        raise HTTPException(status_code=404, detail="Booking not found")
    return {"booking_id": booking_id, "status": status}

# ─── Doctor Booking REST Endpoints ───────────────────────────────────────────────

class DoctorBookingRequest(BaseModel):
    session_id: str
    notes: str | None = None


@app.post("/api/hospitals/{hospital_id}/doctors/{doctor_id}/book")
async def book_doctor_appointment(
    hospital_id: str,
    doctor_id: str,
    req: DoctorBookingRequest,
):
    """Book an appointment with a specific doctor at a hospital."""
    import json as _json
    import uuid
    from datetime import datetime, timezone
    from models.schemas import Hospital as HospitalModel

    with open(settings.hospitals_path) as f:
        raw_hospitals = _json.load(f)
    hospitals = [HospitalModel(**h) for h in raw_hospitals]

    hospital = next((h for h in hospitals if h.id == hospital_id), None)
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    doctor = next((d for d in hospital.doctors if d.id == doctor_id), None)
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if not doctor.available:
        raise HTTPException(
            status_code=409,
            detail=f"Doctor is not available. Next available in {doctor.next_available_minutes} min.",
        )

    booking = DoctorBooking(
        booking_id=f"DB-{uuid.uuid4().hex[:8].upper()}",
        session_id=req.session_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        hospital_id=hospital_id,
        hospital_name=hospital.name,
        doctor_id=doctor_id,
        doctor_name=doctor.name,
        doctor_title=doctor.title,
        specialty=doctor.specialty,
        status="confirmed",
        notes=req.notes,
    )
    save_doctor_booking(booking)
    return booking.model_dump()


@app.get("/api/hospitals/{hospital_id}/doctors")
async def list_hospital_doctors(hospital_id: str):
    """Return doctor roster for a hospital."""
    import json as _json
    from models.schemas import Hospital as HospitalModel

    with open(settings.hospitals_path) as f:
        raw_hospitals = _json.load(f)
    hospitals = [HospitalModel(**h) for h in raw_hospitals]

    hospital = next((h for h in hospitals if h.id == hospital_id), None)
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found")
    return {"hospital_id": hospital_id, "doctors": [d.model_dump() for d in hospital.doctors]}


@app.get("/api/doctor-bookings")
async def list_doctor_bookings():
    bookings = get_all_doctor_bookings()
    return {"count": len(bookings), "bookings": [b.model_dump() for b in bookings]}


@app.patch("/api/doctor-bookings/{booking_id}/status")
async def update_doctor_booking(booking_id: str, status: str):
    found = update_doctor_booking_status(booking_id, status)
    if not found:
        raise HTTPException(status_code=404, detail="Booking not found")
    return {"booking_id": booking_id, "status": status}

# ─── Run ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
