// ─── Patient Profile ─────────────────────────────────────────────────────────
export interface PatientProfile {
  age: number | null;
  sex: string | null;
  symptoms: string[];
  chief_complaint: string | null;
  onset_minutes: number | null;
  pain_scale: number | null;
  conscious: boolean;
  breathing: boolean;
  bleeding: boolean;
  trauma: boolean;
  allergies: string[];
  medications: string[];
  pre_existing_conditions: string[];
  additional_notes: string | null;
}

// ─── Triage ──────────────────────────────────────────────────────────────────
export interface TriageResult {
  severity_level: number; // 1–5
  severity_label: string;
  severity_color: string;
  reasoning: string;
  red_flags: string[];
  recommended_specialties: string[];
  guideline_excerpt: string | null;
}

// ─── Doctor ──────────────────────────────────────────────────
export interface Doctor {
  id: string;
  name: string;
  title: string;
  specialty: string;
  available: boolean;
  next_available_minutes: number;
}

export interface DoctorBooking {
  booking_id: string;
  session_id: string;
  created_at: string;
  hospital_id: string;
  hospital_name: string;
  doctor_id: string;
  doctor_name: string;
  doctor_title: string;
  specialty: string;
  status: "confirmed" | "cancelled";
  notes: string | null;
}

// ─── Hospital ──────────────────────────────────────────────────
export interface Hospital {
  id: string;
  name: string;
  address: string;
  county: string | null;
  area: string | null;
  lat: number;
  lng: number;
  specialties: string[];
  trauma_level: number | null;
  beds_available: number;
  icu_beds_available: number;
  current_wait_minutes: number;
  distance_km: number | null;
  score: number | null;
  doctors: Doctor[];
}

export interface HospitalRecommendation {
  hospital: Hospital;
  match_reason: string;
  eta_minutes: number;
}

// ─── ETA ─────────────────────────────────────────────────────────────────────
export interface ETAResult {
  hospital_id: string;
  hospital_name: string;
  distance_km: number;
  eta_minutes: number;
  method: "google_maps" | "simulated";
}

// ─── ER Summary ───────────────────────────────────────────────────────────────
export interface ERSummary {
  patient_brief: string;
  severity_statement: string;
  primary_recommendation: string;
  eta_statement: string;
  full_text: string;
}

// ─── WebSocket Events ─────────────────────────────────────────────────────────
export type WSStep =
  | "transcript"
  | "status"
  | "patient"
  | "triage"
  | "hospitals"
  | "eta"
  | "summary"
  | "complete"
  | "error";

export interface WebSocketEvent {
  step: WSStep;
  data: Record<string, unknown>;
  session_id: string;
}

// ─── App State ────────────────────────────────────────────────────────────────
export type PipelineStatus =
  | "idle"
  | "recording"
  | "transcribing"
  | "processing"
  | "complete"
  | "error";

export interface AppState {
  status: PipelineStatus;
  sessionId: string | null;
  statusMessage: string;
  transcript: string | null;
  patient: PatientProfile | null;
  triage: TriageResult | null;
  hospitals: HospitalRecommendation[];
  eta: ETAResult | null;
  summary: ERSummary | null;
  error: string | null;
}

// ─── Ambulance Booking ────────────────────────────────────────────────────────
export interface AmbulanceBooking {
  booking_id: string;
  session_id: string;
  created_at: string;
  hospital_id: string;
  hospital_name: string;
  hospital_address: string;
  caller_name: string | null;
  eta_minutes: number;
  status: "dispatched" | "en_route" | "arrived" | "cancelled";
  dispatcher_unit: string;
  notes: string | null;
}

// ─── Stored Patient Record (from /api/patients) ───────────────────────────────
export interface PatientRecord {
  session_id: string;
  created_at: string;
  transcript: string | null;
  patient: PatientProfile | null;
  triage: TriageResult | null;
  top_hospital: HospitalRecommendation | null;
  er_summary: ERSummary | null;
  origin_lat: number | null;
  origin_lng: number | null;
  source: "web" | "phone_call";
  caller_phone: string | null;
}
