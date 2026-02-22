"""
Ambulance Booking Database
===========================
JSON-file-backed store for ambulance bookings.
File: backend/data/ambulance_bookings.json
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Optional

from models.schemas import AmbulanceBooking

_DB_PATH = Path(__file__).parent.parent / "data" / "ambulance_bookings.json"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()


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


def save_booking(booking: AmbulanceBooking) -> None:
    with _lock:
        records = _load()
        records = [r for r in records if r.get("booking_id") != booking.booking_id]
        records.insert(0, booking.model_dump())
        _save(records)


def get_all_bookings() -> list[AmbulanceBooking]:
    with _lock:
        raw = _load()
    result = []
    for r in raw:
        try:
            result.append(AmbulanceBooking(**r))
        except Exception:
            pass
    return result


def get_booking(booking_id: str) -> Optional[AmbulanceBooking]:
    with _lock:
        raw = _load()
    for r in raw:
        if r.get("booking_id") == booking_id:
            try:
                return AmbulanceBooking(**r)
            except Exception:
                return None
    return None


def update_booking_status(booking_id: str, status: str) -> bool:
    with _lock:
        records = _load()
        for r in records:
            if r.get("booking_id") == booking_id:
                r["status"] = status
                _save(records)
                return True
    return False
