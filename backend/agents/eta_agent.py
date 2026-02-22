"""
ETA Estimation Module.
Tries Google Maps Distance Matrix API first; falls back to a
haversine-based simulation using average ambulance speed.
"""
from __future__ import annotations
import math
import httpx
from models.schemas import ETAResult
from config import settings


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


async def _google_maps_eta(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> float | None:
    """Return driving duration in minutes from Google Maps API, or None on failure."""
    if not settings.google_maps_api_key:
        return None
    url = "https://maps.googleapis.com/maps/api/distancematrix/json"
    params = {
        "origins": f"{origin_lat},{origin_lng}",
        "destinations": f"{dest_lat},{dest_lng}",
        "mode": "driving",
        "key": settings.google_maps_api_key,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, params=params)
            data = resp.json()
            duration_sec = data["rows"][0]["elements"][0]["duration"]["value"]
            return round(duration_sec / 60, 1)
    except Exception:
        return None


async def estimate_eta(
    hospital_id: str,
    hospital_name: str,
    hospital_lat: float,
    hospital_lng: float,
    origin_lat: float = 40.7128,
    origin_lng: float = -74.0059,
) -> ETAResult:
    """Fetch ETA from Google Maps or fall back to simulation."""
    dist_km = _haversine_km(origin_lat, origin_lng, hospital_lat, hospital_lng)

    # Try Google Maps
    gm_eta = await _google_maps_eta(origin_lat, origin_lng, hospital_lat, hospital_lng)
    if gm_eta is not None:
        return ETAResult(
            hospital_id=hospital_id,
            hospital_name=hospital_name,
            distance_km=round(dist_km, 2),
            eta_minutes=gm_eta,
            method="google_maps",
        )

    # Simulated fallback: average urban ambulance speed + 2 min dispatch overhead
    eta = (dist_km / settings.avg_ambulance_speed_kmh) * 60 + 2.0
    return ETAResult(
        hospital_id=hospital_id,
        hospital_name=hospital_name,
        distance_km=round(dist_km, 2),
        eta_minutes=round(eta, 1),
        method="simulated",
    )
