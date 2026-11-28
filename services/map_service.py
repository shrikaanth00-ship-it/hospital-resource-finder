"""Map coordinate serialization and directions link generation."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote_plus


def build_directions_url(
    hospital: dict[str, Any],
    origin_lat: Optional[float] = None,
    origin_lng: Optional[float] = None,
) -> str:
    """Build an external Google Maps / OpenStreetMap directions URL without requiring an API key."""
    lat = hospital.get("latitude")
    lng = hospital.get("longitude")
    if lat is not None and lng is not None:
        dest = f"{lat},{lng}"
    else:
        dest_parts = [
            hospital.get("name") or "",
            hospital.get("address") or "",
            hospital.get("area") or "",
            hospital.get("city") or "Bengaluru",
        ]
        dest = quote_plus(", ".join(p for p in dest_parts if p))

    url = f"https://www.google.com/maps/dir/?api=1&destination={dest}"
    if origin_lat is not None and origin_lng is not None:
        url += f"&origin={origin_lat},{origin_lng}"
    return url


def build_osm_directions_url(hospital: dict[str, Any]) -> Optional[str]:
    """Build a direct OpenStreetMap pin link when coordinates exist."""
    lat = hospital.get("latitude")
    lng = hospital.get("longitude")
    if lat is None or lng is None:
        return None
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lng}#map=16/{lat}/{lng}"


def build_map_markers(
    hospitals: list[dict[str, Any]],
    origin_lat: Optional[float] = None,
    origin_lng: Optional[float] = None,
) -> list[dict[str, Any]]:
    """Extract verified/stored coordinates into clean frontend marker objects."""
    markers: list[dict[str, Any]] = []
    for h in hospitals:
        lat = h.get("latitude")
        lng = h.get("longitude")
        if lat is None or lng is None:
            continue
        markers.append(
            {
                "hospital_id": h["hospital_id"],
                "name": h["name"],
                "area": h.get("area") or "",
                "address": h.get("address") or "",
                "phone": h.get("phone") or "",
                "latitude": lat,
                "longitude": lng,
                "verification_status": h["verification_status"],
                "ownership_type": h.get("ownership_type") or "",
                "has_emergency": bool(h.get("has_emergency")),
                "distance_km": h.get("distance_km"),
                "services": h.get("services", [])[:4],
                "facilities": [
                    {"name": f["facility_name"], "status": f["status"]}
                    for f in h.get("facilities", [])[:4]
                ],
                "detail_url": f"/hospitals/{h['hospital_id']}",
                "directions_url": build_directions_url(h, origin_lat, origin_lng),
            }
        )
    return markers
