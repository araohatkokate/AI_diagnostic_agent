"""
Doctor Booking Database
=======================
JSON-file-backed store for doctor appointment bookings.

File: backend/data/doctor_bookings.json
Schema: list of DoctorBooking objects (serialised dicts)

API
---
save_booking(booking)            → writes / overwrites a booking by booking_id
get_booking(booking_id)          → returns one DoctorBooking or None
get_all_bookings()               → returns all bookings, newest first
update_booking_status(id, status)→ updates status field, returns True if found
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Optional

from models.schemas import DoctorBooking

# ── Storage path ──────────────────────────────────────────────────────────────
_DB_PATH = Path(__file__).parent.parent / "data" / "doctor_bookings.json"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load() -> list[dict]:
    if not _DB_PATH.exists():
        return []
    try:
        with open(_DB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save(records: list[dict]) -> None:
    with open(_DB_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)


# ── Public API ────────────────────────────────────────────────────────────────

def save_booking(booking: DoctorBooking) -> None:
    """Insert or overwrite a doctor booking by booking_id."""
    with _lock:
        records = _load()
        records = [r for r in records if r.get("booking_id") != booking.booking_id]
        records.insert(0, booking.model_dump())
        _save(records)


def get_booking(booking_id: str) -> Optional[DoctorBooking]:
    """Return a single DoctorBooking or None."""
    records = _load()
    for r in records:
        if r.get("booking_id") == booking_id:
            return DoctorBooking(**r)
    return None


def get_all_bookings() -> list[DoctorBooking]:
    """Return all bookings, newest first."""
    return [DoctorBooking(**r) for r in _load()]


def update_booking_status(booking_id: str, status: str) -> bool:
    """Update the status of a booking. Returns True if found."""
    with _lock:
        records = _load()
        for r in records:
            if r.get("booking_id") == booking_id:
                r["status"] = status
                _save(records)
                return True
    return False
