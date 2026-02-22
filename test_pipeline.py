import asyncio, traceback, sys
sys.path.insert(0, '/Users/anubhav/Desktop/Projects-Personal/axxess2/backend')

async def test():
    try:
        from agents.extraction_agent import extract_patient_profile
        transcript = '58 year old male, chest pain 9/10, radiating to left arm, conscious'
        print('=== EXTRACTION ===')
        patient = await extract_patient_profile(transcript)
        print(patient.model_dump())
    except Exception as e:
        print('EXTRACTION ERROR:', traceback.format_exc()); return

    try:
        from rag.knowledge_base import retrieve_guidelines
        print('\n=== RAG ===')
        query = patient.chief_complaint or ' '.join(patient.symptoms)
        excerpt = retrieve_guidelines(query)
        print('OK - excerpt len:', len(excerpt))
    except Exception as e:
        print('RAG ERROR:', traceback.format_exc()); return

    try:
        from agents.triage_agent import compute_triage
        print('\n=== TRIAGE ===')
        triage = compute_triage(patient, excerpt)
        print(triage.model_dump())
    except Exception as e:
        print('TRIAGE ERROR:', traceback.format_exc()); return

    try:
        from agents.hospital_agent import recommend_hospitals
        print('\n=== HOSPITALS ===')
        recs = recommend_hospitals(triage)
        print('Top:', recs[0].hospital.name, '| ETA:', recs[0].eta_minutes)
    except Exception as e:
        print('HOSPITAL ERROR:', traceback.format_exc()); return

    try:
        from agents.summary_agent import generate_er_summary
        print('\n=== SUMMARY ===')
        summary = await generate_er_summary(patient, triage, recs[0])
        print(summary.full_text[:300])
    except Exception as e:
        print('SUMMARY ERROR:', traceback.format_exc()); return

    print('\n=== ALL STEPS PASSED ===')

asyncio.run(test())
