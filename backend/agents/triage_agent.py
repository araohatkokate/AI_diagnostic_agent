"""
Triage Severity Engine — ESI-aligned rule-based scoring augmented by RAG.
Returns severity level 1–5 with clinical reasoning and red flags.
"""
from __future__ import annotations
from models.schemas import PatientProfile, TriageResult, SEVERITY_LABELS, SEVERITY_COLORS


# ─── Specialty Mapping ────────────────────────────────────────────────────────

SPECIALTY_MAP: dict[str, list[str]] = {
    "cardiac":       ["cardiology", "interventional cardiology", "cardiovascular surgery"],
    "stroke":        ["neurology", "neurosurgery", "stroke"],
    "trauma":        ["trauma surgery", "orthopedics", "general surgery"],
    "neuro":         ["neurology", "neurosurgery"],
    "respiratory":   ["pulmonology", "respiratory therapy", "critical care"],
    "pediatric":     ["pediatrics", "pediatric surgery", "pediatric cardiology"],
    "burn":          ["burn care", "plastic surgery", "wound care"],
    "obstetric":     ["obstetrics", "gynecology", "maternal-fetal medicine"],
    "toxicology":    ["toxicology", "poison control", "overdose treatment"],
    "eye":           ["ophthalmology", "ocular trauma"],
    "general":       ["general medicine", "emergency medicine", "internal medicine"],
}

# ─── Red-Flag Keyword Sets ────────────────────────────────────────────────────

LEVEL1_SYMPTOM_KEYWORDS = {
    "cardiac arrest", "no pulse", "pulseless", "not breathing",
    "unresponsive", "unconscious", "not conscious",
    "cyanosis", "cyanotic", "blue lips",
    "severe anaphylaxis", "airway obstruction", "stridor",
    "status epilepticus", "continuous seizure",
    "massive bleeding", "exsanguinating",
    "amputation", "severed", "avulsion", "degloving",
    "decapitation", "evisceration", "impalement",
    "choking", "cannot breathe", "not breathing",
}

LEVEL2_SYMPTOM_KEYWORDS = {
    "chest pain", "chest pressure", "crushing chest", "stemi",
    "stroke", "facial droop", "arm weakness", "speech slur", "thunderclap headache",
    "aortic dissection", "tearing chest pain",
    "pulmonary embolism", "shortness of breath", "breathlessness", "dyspnea",
    "anaphylaxis", "allergic reaction",
    "altered mental status", "confusion", "delirium",
    "sepsis", "high fever",
    "hypertensive emergency", "severe hypertension",
    "severe abdominal pain", "abdominal pain",
    "hemorrhage", "heavy bleeding", "severe bleeding", "profuse bleeding",
    "active bleeding", "bleeding heavily", "bleeding out", "bleeding severely",
    "blood loss", "bleeding hard",
    "eclampsia", "seizure in pregnancy",
    "diabetic emergency", "hypoglycemia", "dka",
    "suicide attempt", "overdose",
    "head injury", "traumatic brain", "skull fracture",
    "spinal injury", "neck injury",
    "severe trauma", "major trauma", "traumatic injury",
    "penetrating wound", "stab wound", "gunshot wound",
    "severe burn", "extensive burn",
    "near drowning", "electric shock", "electrocution",
    "paralysis", "cannot move limbs",
}

CARDIAC_KEYWORDS   = {"chest pain", "heart attack", "stemi", "palpitation", "cardiac arrest"}
STROKE_KEYWORDS    = {"stroke", "facial droop", "arm weakness", "speech slur", "thunderclap"}
TRAUMA_KEYWORDS    = {
    "trauma", "accident", "fall", "stabbing", "gunshot", "collision",
    "bite", "bitten", "dog bite", "animal bite", "bit by",
    "laceration", "wound", "injury", "injured", "severed", "amputation",
    "fracture", "broken", "dislocation", "crush",
}
RESPIRATORY_KEYWORDS = {"shortness of breath", "dyspnea", "breathlessness", "stridor", "wheeze", "asthma"}
PEDIATRIC_FLAGS    = {"child", "infant", "baby", "toddler", "newborn"}
BURN_KEYWORDS      = {"burn", "fire", "scalding"}
OBSTETRIC_KEYWORDS = {"pregnancy", "pregnant", "labor", "contractions", "bleeding in pregnancy"}
TOXICOLOGY_KEYWORDS = {"overdose", "poisoning", "toxic", "ingested", "ingestion", "drug overdose"}
NEURO_KEYWORDS     = {"headache", "seizure", "stroke", "neurological", "altered consciousness"}


def _symptoms_lower(patient: PatientProfile) -> set[str]:
    """Create a lower-case token set from all symptom fields."""
    combined = " ".join(patient.symptoms or [])
    if patient.chief_complaint:
        combined += " " + patient.chief_complaint
    if patient.additional_notes:
        combined += " " + patient.additional_notes
    return {t.strip() for t in combined.lower().split()}


def _build_combined_str(patient: PatientProfile) -> str:
    """Return a single ordered lower-case string from all symptom fields — preserves phrases."""
    parts = list(patient.symptoms or [])
    if patient.chief_complaint:
        parts.append(patient.chief_complaint)
    if patient.additional_notes:
        parts.append(patient.additional_notes)
    return " ".join(parts).lower()


def _contains_any(token_set: set[str], keywords: set[str]) -> bool:
    combined = " ".join(token_set)
    return any(kw in combined for kw in keywords)


def _phrase_match(combined_str: str, keywords: set[str]) -> bool:
    """Phrase-aware match — checks keywords against the original ordered string."""
    return any(kw in combined_str for kw in keywords)


# ─── Rule-Based Scoring ───────────────────────────────────────────────────────

def compute_triage(patient: PatientProfile, guideline_excerpt: str = "") -> TriageResult:
    tokens = _symptoms_lower(patient)
    combined_str = _build_combined_str(patient)   # phrase-ordered for multi-word matching

    red_flags: list[str] = []
    recommended_specialties: list[str] = []
    severity = 5  # default: non-urgent

    # ── Level 1 checks ───────────────────────────────────────────
    if not patient.conscious:
        red_flags.append("Patient unconscious")
        severity = 1
    if not patient.breathing:
        red_flags.append("Respiratory arrest / apnea")
        severity = 1
    if any(kw in combined_str for kw in LEVEL1_SYMPTOM_KEYWORDS):
        red_flags.append("Level-1 red flag symptom detected")
        severity = 1

    # ── Level 2 checks ───────────────────────────────────────────
    if severity > 2:
        is_l2 = any(kw in combined_str for kw in LEVEL2_SYMPTOM_KEYWORDS)
        high_pain = (patient.pain_scale or 0) >= 8
        # Active bleeding is always at least ESI 2 — patient can decompensate rapidly
        active_bleeding = patient.bleeding
        # Trauma + any bleeding = high risk
        trauma_with_bleeding = patient.trauma and patient.bleeding
        high_cardiac_risk = (
            _phrase_match(combined_str, CARDIAC_KEYWORDS)
            and (patient.age or 0) >= 45
        )
        if is_l2 or high_pain or active_bleeding or trauma_with_bleeding or high_cardiac_risk:
            severity = 2
            if is_l2:
                red_flags.append("Level-2 emergent symptom detected")
            if active_bleeding:
                red_flags.append("Active bleeding — haemodynamic instability risk")
            if high_pain:
                red_flags.append(f"Severe pain reported ({patient.pain_scale}/10)")
            if trauma_with_bleeding:
                red_flags.append("Traumatic injury with active bleeding")
            if high_cardiac_risk:
                red_flags.append(f"Cardiac risk elevated: patient age {patient.age}")

    # ── Level 3 checks ───────────────────────────────────────────
    if severity > 3:
        moderate_pain = (patient.pain_scale or 0) >= 5
        has_fever = any(kw in combined_str for kw in {"fever", "temperature", "febrile"})
        has_vomiting = any(kw in combined_str for kw in {"vomiting", "vomit", "nausea"})
        has_fracture = any(kw in combined_str for kw in {"fracture", "broken bone", "dislocation"})
        # Any trauma (even without current bleeding) needs at least ESI 3
        has_trauma = patient.trauma or _phrase_match(combined_str, TRAUMA_KEYWORDS)
        if moderate_pain or has_fever or has_vomiting or has_fracture or has_trauma:
            severity = 3
            if has_trauma and not (patient.bleeding):
                red_flags.append("Traumatic mechanism — monitoring required")

    # ── Level 4 checks ───────────────────────────────────────────
    if severity > 4:
        minor_injury = any(kw in combined_str for kw in {"laceration", "cut", "sprain", "minor"})
        if minor_injury or (patient.pain_scale or 0) in range(1, 5):
            severity = 4

    # ── Specialty matching ────────────────────────────────────────
    if _phrase_match(combined_str, CARDIAC_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["cardiac"])
    if _phrase_match(combined_str, STROKE_KEYWORDS) or _phrase_match(combined_str, NEURO_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["neuro"])
        recommended_specialties.extend(SPECIALTY_MAP["stroke"])
    if _phrase_match(combined_str, TRAUMA_KEYWORDS) or patient.trauma:
        recommended_specialties.extend(SPECIALTY_MAP["trauma"])
    if _phrase_match(combined_str, RESPIRATORY_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["respiratory"])
    if _phrase_match(combined_str, PEDIATRIC_FLAGS) or (patient.age and patient.age < 14):
        recommended_specialties.extend(SPECIALTY_MAP["pediatric"])
    if _phrase_match(combined_str, BURN_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["burn"])
    if _phrase_match(combined_str, OBSTETRIC_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["obstetric"])
    if _phrase_match(combined_str, TOXICOLOGY_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["toxicology"])

    if not recommended_specialties:
        recommended_specialties.extend(SPECIALTY_MAP["general"])

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_specialties = []
    for s in recommended_specialties:
        if s not in seen:
            seen.add(s)
            unique_specialties.append(s)

    # ── Build reasoning string ────────────────────────────────────
    reasoning_parts = []
    if red_flags:
        reasoning_parts.append(f"Red flags identified: {', '.join(red_flags)}.")
    if patient.age:
        reasoning_parts.append(f"Patient is {patient.age} years old.")
    if patient.conscious is False:
        reasoning_parts.append("Patient is unconscious.")
    if patient.pain_scale:
        reasoning_parts.append(f"Pain scale reported: {patient.pain_scale}/10.")
    if patient.bleeding:
        reasoning_parts.append("Active bleeding reported.")
    reasoning_parts.append(
        f"Assigned ESI Level {severity}: {SEVERITY_LABELS[severity]}."
    )
    reasoning = " ".join(reasoning_parts)

    return TriageResult(
        severity_level=severity,
        severity_label=SEVERITY_LABELS[severity],
        severity_color=SEVERITY_COLORS[severity],
        reasoning=reasoning,
        red_flags=red_flags,
        recommended_specialties=unique_specialties,
        guideline_excerpt=guideline_excerpt,
    )
