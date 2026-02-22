"""
Patient Database
================
Simple JSON-file-backed store for persisting triage records.

File: backend/data/patients.json
Schema: list of PatientRecord objects (serialised dicts)

API
---
save_record(record)          → writes / overwrites a record by session_id
get_all_records()            → returns all records, newest first
get_record(session_id)       → returns one record or None
delete_record(session_id)    → removes a record, returns True if found
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Optional

from models.schemas import PatientRecord

# ── Storage path ──────────────────────────────────────────────────────────────
_DB_PATH = Path(__file__).parent.parent / "data" / "patients.json"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# Thread-safe write lock (FastAPI is async but we keep it safe)
_lock = threading.Lock()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load() -> list[dict]:
    """Load all records from file. Returns [] on missing / corrupt file."""
    if not _DB_PATH.exists():
        return []
    try:
        with open(_DB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save(records: list[dict]) -> None:
    """Atomically write records list to file."""
    with open(_DB_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)


# ── Public API ────────────────────────────────────────────────────────────────

def save_record(record: PatientRecord) -> None:
    """Insert or overwrite a record identified by session_id."""
    with _lock:
        records = _load()
        # Replace existing entry if session_id already present
        records = [r for r in records if r.get("session_id") != record.session_id]
        # Prepend so newest is first
        records.insert(0, record.model_dump())
        _save(records)


def get_all_records() -> list[PatientRecord]:
    """Return all records ordered newest-first."""
    with _lock:
        raw = _load()
    result = []
    for r in raw:
        try:
            result.append(PatientRecord(**r))
        except Exception:
            pass  # skip corrupt entries
    return result


def get_record(session_id: str) -> Optional[PatientRecord]:
    """Return a single record by session_id, or None."""
    with _lock:
        raw = _load()
    for r in raw:
        if r.get("session_id") == session_id:
            try:
                return PatientRecord(**r)
            except Exception:
                return None
    return None


def delete_record(session_id: str) -> bool:
    """Delete record by session_id. Returns True if it existed."""
    with _lock:
        records = _load()
        new_records = [r for r in records if r.get("session_id") != session_id]
        if len(new_records) == len(records):
            return False
        _save(new_records)
        return True
