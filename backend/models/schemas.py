from __future__ import annotations
from enum import IntEnum
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator


# ─── Triage Severity (ESI 1–5) ───────────────────────────────────────────────

class SeverityLevel(IntEnum):
    IMMEDIATE   = 1   # Life-threatening — resuscitation required
    EMERGENT    = 2   # High risk — could deteriorate
    URGENT      = 3   # Stable but multiple resources needed
    LESS_URGENT = 4   # Stable, one resource needed
    NON_URGENT  = 5   # Stable, no resources needed


SEVERITY_LABELS = {
    1: "IMMEDIATE",
    2: "EMERGENT",
    3: "URGENT",
    4: "LESS-URGENT",
    5: "NON-URGENT",
}

SEVERITY_COLORS = {
    1: "#FF1744",
    2: "#FF6D00",
    3: "#FFD600",
    4: "#00C853",
    5: "#1565C0",
}


# ─── Patient Profile ─────────────────────────────────────────────────────────

class PatientProfile(BaseModel):
    age: Optional[int] = None
    sex: Optional[str] = None                       # M / F / Unknown
    symptoms: list[str] = Field(default_factory=list)
    chief_complaint: Optional[str] = None
    onset_minutes: Optional[int] = None             # how long ago symptoms started
    pain_scale: Optional[int] = None                # 0–10
    conscious: bool = True
    breathing: bool = True
    bleeding: bool = False
    trauma: bool = False
    allergies: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    pre_existing_conditions: list[str] = Field(default_factory=list)
    additional_notes: Optional[str] = None

    @field_validator("conscious", "breathing", mode="before")
    @classmethod
    def _default_true_if_none(cls, v: object) -> object:
        """LLM may return null when status is unknown — assume safe defaults."""
        return True if v is None else v

    @field_validator("bleeding", "trauma", mode="before")
    @classmethod
    def _default_false_if_none(cls, v: object) -> object:
        return False if v is None else v

    @field_validator('symptoms', 'allergies', 'medications', 'pre_existing_conditions', mode='before')
    @classmethod
    def coerce_list_field(cls, v: Any) -> list:
        """Coerce None / string to list."""
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        if isinstance(v, list):
            return [str(i) for i in v if i]
        return []

    @field_validator('sex', 'chief_complaint', 'additional_notes', mode='before')
    @classmethod
    def coerce_str_field(cls, v: Any) -> Optional[str]:
        """LLMs sometimes return [] or {} for optional string fields — coerce to None."""
        if v is None or v == [] or v == {} or v == "":
            return None
        if isinstance(v, list):
            return ", ".join(str(i) for i in v) if v else None
        return v

    @field_validator('age', 'onset_minutes', 'pain_scale', mode='before')
    @classmethod
    def coerce_int_field(cls, v: Any) -> Optional[int]:
        """Coerce empty lists / empty strings to None for int fields."""
        if v is None or v == [] or v == "" or v == {}:
            return None
        try:
            return int(v)
        except (TypeError, ValueError):
            return None


# ─── Triage Result ───────────────────────────────────────────────────────────

class TriageResult(BaseModel):
    severity_level: int
    severity_label: str
    severity_color: str
    reasoning: str
    red_flags: list[str] = Field(default_factory=list)
    recommended_specialties: list[str] = Field(default_factory=list)
    guideline_excerpt: Optional[str] = None        # RAG-retrieved chunk


# ─── Hospital ────────────────────────────────────────────────────────────────

class Doctor(BaseModel):
    id: str
    name: str
    title: str = "MD"
    specialty: str
    available: bool = True
    next_available_minutes: int = 0               # 0 if available now


class Hospital(BaseModel):
    id: str
    name: str
    address: str
    county: Optional[str] = None                   # e.g. "Dallas County", "Collin County"
    area: Optional[str] = None                     # e.g. "Frisco", "Richardson"
    lat: float
    lng: float
    specialties: list[str]
    trauma_level: Optional[int] = None             # 1 = highest
    beds_available: int
    icu_beds_available: int
    current_wait_minutes: int
    distance_km: Optional[float] = None            # filled at runtime
    score: Optional[float] = None                  # filled at runtime
    doctors: list[Doctor] = Field(default_factory=list)


class HospitalRecommendation(BaseModel):
    hospital: Hospital
    match_reason: str
    eta_minutes: float


# ─── ETA ─────────────────────────────────────────────────────────────────────

class ETAResult(BaseModel):
    hospital_id: str
    hospital_name: str
    distance_km: float
    eta_minutes: float
    method: str                                     # "google_maps" | "simulated"


# ─── ER Summary ──────────────────────────────────────────────────────────────

class ERSummary(BaseModel):
    patient_brief: str
    severity_statement: str
    primary_recommendation: str
    eta_statement: str
    full_text: str


# ─── Pipeline Payloads ───────────────────────────────────────────────────────

class PipelineState(BaseModel):
    """Holds the full pipeline state as it progresses through agent steps."""
    session_id: str
    transcript: Optional[str] = None
    patient: Optional[PatientProfile] = None
    triage: Optional[TriageResult] = None
    hospitals: list[HospitalRecommendation] = Field(default_factory=list)
    er_summary: Optional[ERSummary] = None
    error: Optional[str] = None


class WebSocketEvent(BaseModel):
    """Events streamed over WebSocket to the frontend."""
    step: str          # "transcript" | "patient" | "triage" | "hospitals" | "summary" | "error"
    data: dict
    session_id: str


# ─── Patient Record (persisted to DB) ────────────────────────────────────────

class PatientRecord(BaseModel):
    """A complete triage record stored in the patient database."""
    session_id: str
    created_at: str                                 # ISO-8601 timestamp
    transcript: Optional[str] = None
    patient: Optional[PatientProfile] = None
    triage: Optional[TriageResult] = None
    top_hospital: Optional[HospitalRecommendation] = None
    er_summary: Optional[ERSummary] = None
    origin_lat: Optional[float] = None
    origin_lng: Optional[float] = None
    source: str = "web"                             # "web" | "phone_call"
    caller_phone: Optional[str] = None             # E.164 phone number if source=phone_call


# ─── Doctor Booking ─────────────────────────────────────────────────────────

class DoctorBooking(BaseModel):
    booking_id: str
    session_id: str
    created_at: str
    hospital_id: str
    hospital_name: str
    doctor_id: str
    doctor_name: str
    doctor_title: str = "MD"
    specialty: str
    status: str = "confirmed"                      # confirmed | cancelled
    notes: Optional[str] = None


# ─── Phone Call Session ───────────────────────────────────────────────────────

# ─── Ambulance Booking ───────────────────────────────────────────────────────

class AmbulanceBooking(BaseModel):
    booking_id: str
    session_id: str
    created_at: str
    hospital_id: str
    hospital_name: str
    hospital_address: str
    caller_name: Optional[str] = None
    eta_minutes: float
    status: str = "dispatched"              # dispatched | en_route | arrived | cancelled
    dispatcher_unit: str = "Unit A-1"
    notes: Optional[str] = None


# ─── Chat Session ─────────────────────────────────────────────────────────────

class ConversationMessage(BaseModel):
    role: str           # "system" | "user" | "assistant"
    content: str


class CallState(str):
    COLLECTING  = "collecting"
    TRIAGING    = "triaging"
    DONE        = "done"


class CallSession(BaseModel):
    """In-memory state for a live Twilio phone call."""
    call_sid: str
    caller_phone: str = "unknown"
    messages: list[ConversationMessage] = Field(default_factory=list)
    # Running concatenation of everything the caller has said
    transcript_accumulator: str = ""
    state: str = "collecting"                       # collecting | triaging | done
    session_id: Optional[str] = None               # pipeline session_id once started
    # Filled once triage pipeline completes
    pipeline_result: Optional[dict] = None
