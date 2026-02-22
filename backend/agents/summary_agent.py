"""
ER Handoff Summary Generator.
Produces a structured narrative summary for ER staff using GPT-4o.
"""
from __future__ import annotations
from openai import AsyncOpenAI
from models.schemas import PatientProfile, TriageResult, HospitalRecommendation, ERSummary
from config import settings


SUMMARY_SYSTEM_PROMPT = """You are a clinical AI assistant generating an Emergency Room intake summary.

Write a structured ER handoff summary for clinical staff that is:
- Concise (< 120 words)
- Clinically precise
- Formatted as a standard ER intake note

Required sections:
PATIENT:      [age] [sex] — [chief complaint]
ONSET:        [duration/time]
VITALS/FLAGS: [pain scale, consciousness, breathing, bleeding, trauma]
TRIAGE:       Level [N] — [label]
TARGET UNIT:  [hospital name] — [specialties]
ETA:          [minutes] minutes
ACTION:       One sentence on what ER staff should prepare

Tone: professional, urgent where appropriate, clinical.
"""


async def generate_er_summary(
    patient: PatientProfile,
    triage: TriageResult,
    top_recommendation: HospitalRecommendation,
) -> ERSummary:
    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.llm_base_url,
    )

    user_content = f"""
Patient Profile:
- Age: {patient.age}, Sex: {patient.sex}
- Chief Complaint: {patient.chief_complaint}
- Symptoms: {', '.join(patient.symptoms or [])}
- Onset: {patient.onset_minutes} minutes ago
- Pain: {patient.pain_scale}/10
- Conscious: {patient.conscious}, Breathing: {patient.breathing}
- Bleeding: {patient.bleeding}, Trauma: {patient.trauma}
- Pre-existing: {', '.join(patient.pre_existing_conditions or []) or 'None reported'}
- Medications: {', '.join(patient.medications or []) or 'None reported'}

Triage:
- Level: {triage.severity_level} — {triage.severity_label}
- Red Flags: {', '.join(triage.red_flags) if triage.red_flags else 'None'}
- Reasoning: {triage.reasoning}

Recommended Hospital: {top_recommendation.hospital.name}
- Specialties: {', '.join(top_recommendation.hospital.specialties[:4])}
- Beds Available: {top_recommendation.hospital.beds_available}
- ICU Beds: {top_recommendation.hospital.icu_beds_available}
- ETA: {top_recommendation.eta_minutes} minutes
- Match Reason: {top_recommendation.match_reason}

Generate the ER intake summary now.
"""

    response = await client.chat.completions.create(
        model=settings.model_summary,
        messages=[
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        temperature=0.2,
        max_tokens=400,
    )

    full_text = response.choices[0].message.content.strip()

    # Extract individual sections for structured display
    h = top_recommendation.hospital
    patient_brief = (
        f"{patient.age or '?'}{patient.sex or '?'}, "
        f"{patient.chief_complaint or ', '.join((patient.symptoms or [])[:2])}"
    )
    severity_statement = f"ESI Level {triage.severity_level} — {triage.severity_label}"
    primary_recommendation = f"{h.name} ({', '.join(h.specialties[:2])})"
    eta_statement = f"{top_recommendation.eta_minutes} min via ambulance"

    return ERSummary(
        patient_brief=patient_brief,
        severity_statement=severity_statement,
        primary_recommendation=primary_recommendation,
        eta_statement=eta_statement,
        full_text=full_text,
    )
