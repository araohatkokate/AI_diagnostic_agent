"""
Hospital Matching & Recommendation Engine.
Scores hospitals based on specialty match, bed availability, trauma level,
distance, and ER wait time. Returns the top 2 recommended hospitals.
"""
from __future__ import annotations
import json
import math
from models.schemas import Hospital, HospitalRecommendation, TriageResult
from config import settings


# ─── Scoring Weights ──────────────────────────────────────────────────────────

W_SPECIALTY_MATCH   = 40.0
W_TRAUMA_LEVEL      = 15.0   # higher score for higher trauma capability
W_BED_AVAILABILITY  = 15.0
W_ICU_AVAILABILITY  = 15.0
W_DISTANCE          = -10.0  # penalty per km
W_WAIT_TIME         = -5.0   # penalty per 10 min wait
W_LOAD_BALANCE      = 5.0    # reward sparse hospitals (total available beds)


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in km between two lat/lng points."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def _load_hospitals() -> list[Hospital]:
    with open(settings.hospitals_path, "r") as f:
        raw = json.load(f)
    return [Hospital(**h) for h in raw]


def _score_hospital(
    h: Hospital,
    needed_specialties: list[str],
    severity: int,
    origin_lat: float = 32.7767,      # default: Dallas, TX
    origin_lng: float = -96.7970,
) -> float:
    score = 0.0

    # Specialty match
    h_spc = {s.lower() for s in h.specialties}
    n_spc = {s.lower() for s in needed_specialties}
    matched = len(h_spc & n_spc)
    score += W_SPECIALTY_MATCH * (matched / max(len(n_spc), 1))

    # Trauma level (level 1 is best = higher weight)
    if h.trauma_level:
        trauma_score = (4 - h.trauma_level) / 3  # 1→1.0, 2→0.67, 3→0.33
        score += W_TRAUMA_LEVEL * trauma_score

    # Bed availability (normalised against 10)
    bed_score = min(h.beds_available, 10) / 10
    score += W_BED_AVAILABILITY * bed_score

    # ICU availability — more important at severity 1 & 2
    icu_weight = W_ICU_AVAILABILITY * (1.5 if severity <= 2 else 1.0)
    icu_score = min(h.icu_beds_available, 5) / 5
    score += icu_weight * icu_score

    # Distance penalty
    dist = _haversine_km(origin_lat, origin_lng, h.lat, h.lng)
    h.distance_km = round(dist, 2)
    score += W_DISTANCE * dist

    # Wait time penalty (per 10 min)
    score += W_WAIT_TIME * (h.current_wait_minutes / 10)

    # Load balance bonus (hospitals with more free beds absorb patients better)
    total_free = h.beds_available + h.icu_beds_available
    score += W_LOAD_BALANCE * min(total_free, 10) / 10

    h.score = round(score, 3)
    return score


def _match_reason(h: Hospital, needed: list[str], severity: int) -> str:
    matched = [s for s in h.specialties if s.lower() in {n.lower() for n in needed}]
    parts = []
    if matched:
        parts.append(f"Specialty match: {', '.join(matched)}")
    if h.trauma_level == 1:
        parts.append("Level-1 trauma center")
    if h.icu_beds_available > 0 and severity <= 2:
        parts.append(f"{h.icu_beds_available} ICU beds available")
    if h.beds_available > 0:
        parts.append(f"{h.beds_available} beds available")
    if h.current_wait_minutes <= 10:
        parts.append(f"Low ER wait ({h.current_wait_minutes} min)")
    return "; ".join(parts) if parts else "Best available match"


def recommend_hospitals(
    triage: TriageResult,
    origin_lat: float = 40.7128,
    origin_lng: float = -74.0059,
    top_k: int = 2,
) -> list[HospitalRecommendation]:
    """Score all hospitals and return top-k recommendations."""
    hospitals = _load_hospitals()
    needed = triage.recommended_specialties

    for h in hospitals:
        _score_hospital(h, needed, triage.severity_level, origin_lat, origin_lng)

    ranked = sorted(hospitals, key=lambda h: h.score or 0, reverse=True)[:top_k]

    # ETA inline calculation (preliminary — detailed in eta_agent)
    speed = settings.avg_ambulance_speed_kmh
    recommendations = []
    for h in ranked:
        eta = (h.distance_km / speed) * 60  # minutes
        reason = _match_reason(h, needed, triage.severity_level)
        recommendations.append(
            HospitalRecommendation(
                hospital=h,
                match_reason=reason,
                eta_minutes=round(eta, 1),
            )
        )

    return recommendations
