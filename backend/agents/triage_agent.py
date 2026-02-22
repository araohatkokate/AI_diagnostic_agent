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
    "urology":       ["urology", "urological surgery"],
    "nephrology":    ["nephrology", "urology", "interventional radiology"],
    "hepatology":    ["hepatology", "gastroenterology", "general surgery"],
    "vascular":      ["vascular surgery", "cardiovascular surgery"],
    "spinal":        ["neurosurgery", "spine surgery", "orthopedics"],
    "general":       ["general medicine", "emergency medicine", "internal medicine"],
}

# ─── Critical Body Part Priority Map ─────────────────────────────────────────
# Maps canonical body-part name → minimum ESI level (lower = more severe)
# If the computed ESI is numerically higher (less urgent) than this minimum,
# the body part finding escalates it upward.

CRITICAL_BODY_PARTS: dict[str, int] = {
    "heart":     1,   # Cardiac — immediate life threat
    "aorta":     1,   # Major vessel — exsanguination risk
    "brain":     1,   # Neurological — irreversible damage window
    "spine":     2,   # Spinal cord — paralysis risk
    "liver":     2,   # Highly vascular solid organ
    "spleen":    2,   # Highly vascular solid organ
    "kidney":    2,   # Paired organ but renal crisis is urgent
    "lung":      2,   # Respiratory compromise
    "testicle":  2,   # Torsion / trauma — time-sensitive
    "eye":       3,   # Vision-threatening
    "neck":      2,   # Airway / vascular proximity
    "ovary":     2,   # Torsion — time-sensitive
}

# Colloquial / anatomical aliases → canonical key in CRITICAL_BODY_PARTS
BODY_PART_ALIASES: dict[str, str] = {
    # heart / vascular
    "cardiac": "heart", "coronary": "heart", "myocardium": "heart",
    "myocardial": "heart",
    "aortic": "aorta",
    # brain / head
    "head": "brain", "skull": "brain", "cranium": "brain",
    "cranial": "brain", "cerebral": "brain", "intracranial": "brain",
    # spine
    "spinal": "spine", "vertebra": "spine", "vertebral": "spine",
    "disc": "spine", "cord": "spine",
    # liver / abdomen
    "hepatic": "liver", "abdomen": "liver", "abdominal": "liver",
    "belly": "liver", "stomach": "liver",
    # spleen
    "splenic": "spleen",
    # kidney / flank
    "renal": "kidney", "flank": "kidney", "kidneys": "kidney",
    # lung / chest
    "pulmonary": "lung", "lungs": "lung", "chest": "lung",
    "thoracic": "lung", "thorax": "lung",
    # testicle — colloquial
    "testicles": "testicle", "testicular": "testicle",
    "balls": "testicle", "ball": "testicle",
    "nut": "testicle", "nuts": "testicle", "groin": "testicle",
    "scrotum": "testicle", "scrotal": "testicle",
    # eye
    "eyes": "eye", "ocular": "eye", "orbital": "eye", "retina": "eye",
    "retinal": "eye",
    # neck / throat / airway
    "throat": "neck", "windpipe": "neck", "trachea": "neck",
    "carotid": "neck", "jugular": "neck",
    # ovary
    "ovarian": "ovary", "ovaries": "ovary",
}

# Maps critical body part → recommended specialty key in SPECIALTY_MAP
BODY_PART_SPECIALTY: dict[str, str] = {
    "heart":    "cardiac",
    "aorta":    "vascular",
    "brain":    "neuro",
    "spine":    "spinal",
    "liver":    "hepatology",
    "spleen":   "hepatology",
    "kidney":   "nephrology",
    "lung":     "respiratory",
    "testicle": "urology",
    "eye":      "eye",
    "neck":     "vascular",
    "ovary":    "urology",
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
TRAUMA_KEYWORDS    = {  # broad — used only for specialty matching
    "trauma", "accident", "fall", "stabbing", "gunshot", "collision",
    "bite", "bitten", "dog bite", "animal bite", "bit by",
    "laceration", "wound", "injury", "injured", "severed", "amputation",
    "fracture", "broken", "dislocation", "crush",
}

# High-mechanism trauma that alone justifies at least ESI 3
SIGNIFICANT_TRAUMA_KEYWORDS = {
    "accident", "collision", "rollover", "mvc",
    "stabbing", "stab", "gunshot", "shot", "bullet",
    "bite", "bitten", "dog bite", "animal bite", "bit by",
    "amputation", "severed", "degloving", "crush", "crushing",
    "fell from", "fall from", "fell off", "fell down stairs",
    "high-speed", "high speed",
    "assaulted", "assault", "attacked",
    "fracture", "broken bone", "dislocation",
}
RESPIRATORY_KEYWORDS = {"shortness of breath", "dyspnea", "breathlessness", "stridor", "wheeze", "asthma"}
PEDIATRIC_FLAGS    = {"child", "infant", "baby", "toddler", "newborn"}
BURN_KEYWORDS      = {"burn", "fire", "scalding"}
TOXICOLOGY_KEYWORDS = {"overdose", "poisoning", "toxic", "ingested", "ingestion", "drug overdose"}

# Obstetric urgency tiers
# ESI 1 — imminent/active delivery, uncontrolled obstetric hemorrhage
OBSTETRIC_IMMINENT_KEYWORDS = {
    "crowning", "baby crowning", "baby coming out", "delivering now",
    "birth now", "giving birth", "baby is coming", "head is out",
    "cord prolapse", "umbilical cord out", "breech delivery",
    "uncontrolled obstetric bleeding", "postpartum hemorrhage",
    "massive obstetric bleeding",
}
# ESI 2 — active labor, major obstetric emergency
OBSTETRIC_EMERGENT_KEYWORDS = {
    "labor", "labour", "active labor", "contractions", "contraction",
    "water broke", "waters broke", "membranes ruptured", "amniotic fluid",
    "eclampsia", "preeclampsia", "pre-eclampsia",
    "placenta abruption", "placental abruption", "abruption",
    "placenta previa", "ectopic pregnancy", "ectopic rupture",
    "miscarriage", "pregnancy loss", "fetal distress",
    "childbirth", "child birth", "delivering", "in labor",
    "pregnancy complication", "obstetric emergency",
    "bleeding in pregnancy", "vaginal bleeding pregnant",
    "preterm labor", "premature labor",
}
# ESI 3 — stable pregnancy concern
OBSTETRIC_KEYWORDS = {
    "pregnancy", "pregnant", "prenatal", "antenatal", "gestational",
    "trimester",
}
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


def _detect_critical_body_parts(combined_str: str) -> dict[str, int]:
    """
    Scan the combined symptom/complaint string for critical body-part references.
    Returns a dict of { canonical_part: min_esi_level } for every part found.
    Uses strict word-boundary matching to avoid false positives like
    'liver' matching inside 'delivering'.
    """
    import re
    # Build a set of whole words from the combined string
    words = set(re.findall(r"[a-z]+", combined_str))

    found: dict[str, int] = {}

    def _register(canonical: str) -> None:
        if canonical in CRITICAL_BODY_PARTS:
            found[canonical] = CRITICAL_BODY_PARTS[canonical]

    # Check canonical names — word-boundary only
    for part in CRITICAL_BODY_PARTS:
        if part in words:
            _register(part)

    # Check aliases — word-boundary only
    for alias, canonical in BODY_PART_ALIASES.items():
        if alias in words:
            _register(canonical)

    return found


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

    # ── Obstetric checks (before general level scoring) ─────────
    if _phrase_match(combined_str, OBSTETRIC_IMMINENT_KEYWORDS):
        red_flags.append("Imminent delivery / critical obstetric emergency")
        severity = min(severity, 1)
    elif _phrase_match(combined_str, OBSTETRIC_EMERGENT_KEYWORDS):
        red_flags.append("Active labor or major obstetric emergency — immediate assessment required")
        severity = min(severity, 2)
    elif _phrase_match(combined_str, OBSTETRIC_KEYWORDS):
        red_flags.append("Pregnancy-related complaint — obstetric review needed")
        severity = min(severity, 3)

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
        # Only HIGH-mechanism trauma escalates to ESI 3 without other severity factors
        has_significant_trauma = (
            _phrase_match(combined_str, SIGNIFICANT_TRAUMA_KEYWORDS)
            or (patient.trauma and (patient.pain_scale or 0) >= 5)
        )
        if moderate_pain or has_fever or has_vomiting or has_fracture or has_significant_trauma:
            severity = 3
            if has_significant_trauma and not patient.bleeding:
                red_flags.append("Traumatic mechanism — monitoring required")

    # ── Level 4 checks ───────────────────────────────────────────
    if severity > 4:
        # Minor trauma (fall, slip, trip) or low pain settles here
        minor_trauma = _phrase_match(combined_str, {"fall", "fell", "slip", "trip", "sprain", "strain"})
        minor_injury = any(kw in combined_str for kw in {"laceration", "cut", "sprain", "minor"})
        if minor_injury or minor_trauma or patient.trauma or (patient.pain_scale or 0) in range(1, 5):
            severity = 4

    # ── Critical body-part escalation ─────────────────────────────
    # Check for high-priority anatomical involvement and escalate ESI if needed.
    critical_parts = _detect_critical_body_parts(combined_str)
    if critical_parts:
        min_esi_from_parts = min(critical_parts.values())  # lower = more urgent
        if min_esi_from_parts < severity:
            old_severity = severity
            severity = min_esi_from_parts
            escalated_parts = [p for p, lvl in critical_parts.items() if lvl <= old_severity]
            red_flags.append(
                f"Critical body part involvement detected: "
                f"{', '.join(escalated_parts)} — severity escalated to ESI {severity}"
            )
        else:
            # Still note the involvement even if ESI didn't change
            red_flags.append(
                f"High-priority body part(s) involved: {', '.join(critical_parts.keys())}"
            )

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
    if (
        _phrase_match(combined_str, OBSTETRIC_IMMINENT_KEYWORDS)
        or _phrase_match(combined_str, OBSTETRIC_EMERGENT_KEYWORDS)
        or _phrase_match(combined_str, OBSTETRIC_KEYWORDS)
    ):
        recommended_specialties.extend(SPECIALTY_MAP["obstetric"])
    if _phrase_match(combined_str, TOXICOLOGY_KEYWORDS):
        recommended_specialties.extend(SPECIALTY_MAP["toxicology"])

    # Body-part specialty routing
    for part in critical_parts:
        specialty_key = BODY_PART_SPECIALTY.get(part)
        if specialty_key and specialty_key in SPECIALTY_MAP:
            recommended_specialties.extend(SPECIALTY_MAP[specialty_key])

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
