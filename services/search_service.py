"""Hospital search, filtering, Haversine distance, relevance sorting, and emergency workflow."""

from __future__ import annotations

import math
import sqlite3
from typing import Any, Optional

from models.hospital_model import fetch_public_hospitals


# Reference centroids for Bengaluru localities when user selects an area + radius without GPS
BENGALURU_AREA_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mg road": (12.9756, 77.6066),
    "old airport road": (12.9584, 77.6489),
    "bannerghatta road": (12.8948, 77.5986),
    "kalasipalya": (12.9636, 77.5742),
    "koramangala": (12.9352, 77.6245),
    "jayanagar": (12.9250, 77.5938),
    "shivajinagar": (12.9857, 77.6057),
    "malleswaram": (13.0031, 77.5643),
    "hebbal": (13.0358, 77.5970),
    "new bel road": (13.0285, 77.5649),
    "whitefield": (12.9698, 77.7499),
    "electronic city": (12.8399, 77.6770),
    "indiranagar": (12.9784, 77.6408),
    "bellandur": (12.9260, 77.6762),
    "yelahanka": (13.1007, 77.5963),
    "btm layout": (12.9166, 77.6101),
    "hsr layout": (12.9121, 77.6446),
    "rajajinagar": (12.9982, 77.5530),
    "marathahalli": (12.9592, 77.6974),
}

ALLOWED_RADII_KM = {2.0, 5.0, 10.0, 20.0, 50.0}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    r_earth = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return round(2.0 * r_earth * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)), 2)


def _parse_float(val: Any, low: float, high: float) -> Optional[float]:
    if val is None or str(val).strip() == "":
        return None
    try:
        num = float(str(val).strip())
    except ValueError:
        return None
    return num if low <= num <= high else None


def validate_search_params(raw_args: dict[str, Any], emergency_only: bool = False) -> dict[str, Any]:
    """Sanitize and normalize user search inputs (Algorithm Step 1 & 2)."""
    q = str(raw_args.get("q") or "").strip()[:120]
    area = str(raw_args.get("area") or "").strip()[:80]
    if area.lower() in {"all", "all areas", "any", "default", "bengaluru (all areas)"}:
        area = ""
    service = str(raw_args.get("service") or "").strip()[:80]
    if service.lower() in {"all", "any", "default"}:
        service = ""
    facility = str(raw_args.get("facility") or "").strip()[:80]
    if facility.lower() in {"all", "any", "default"}:
        facility = ""

    radius_val = _parse_float(raw_args.get("radius"), 0.5, 100.0)
    lat = _parse_float(raw_args.get("lat"), -90.0, 90.0)
    lng = _parse_float(raw_args.get("lng"), -180.0, 180.0)
    if lat is None or lng is None:
        lat, lng = None, None

    sort_by = str(raw_args.get("sort") or "relevance").strip().lower()
    if sort_by not in {"relevance", "distance", "name", "verified"}:
        sort_by = "relevance"

    view_mode = str(raw_args.get("view") or "split").strip().lower()
    if view_mode not in {"split", "list", "map"}:
        view_mode = "split"

    emergency = emergency_only or str(raw_args.get("emergency") or "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if emergency and not service:
        service = "Emergency"

    return {
        "q": q,
        "area": area,
        "service": service,
        "facility": facility,
        "radius": radius_val,
        "lat": lat,
        "lng": lng,
        "sort": sort_by,
        "view": view_mode,
        "emergency": emergency,
    }


def resolve_reference_Origin(params: dict[str, Any]) -> tuple[Optional[float], Optional[float], str]:
    """Determine reference origin coordinates from GPS or selected Bengaluru locality."""
    if params["lat"] is not None and params["lng"] is not None:
        return params["lat"], params["lng"], "Your selected coordinates"
    area_key = params["area"].strip().lower()
    if area_key and area_key in BENGALURU_AREA_COORDS:
        lat, lng = BENGALURU_AREA_COORDS[area_key]
        return lat, lng, f"{params['area']} center"
    if params["emergency"]:
        lat, lng = BENGALURU_AREA_COORDS["bengaluru"]
        return lat, lng, "Bengaluru city center"
    return None, None, ""


def search_hospitals(
    conn: sqlite3.Connection,
    raw_args: dict[str, Any],
    *,
    emergency_only: bool = False,
    log_query: bool = True,
) -> dict[str, Any]:
    """Execute the 8-step Hospital Search Algorithm from Blueprint Section 7."""
    params = validate_search_params(raw_args, emergency_only=emergency_only)
    all_hospitals = fetch_public_hospitals(conn)
    ref_lat, ref_lng, origin_label = resolve_reference_Origin(params)

    q_lower = params["q"].lower()
    area_lower = params["area"].lower()
    svc_lower = params["service"].lower()
    fac_lower = params["facility"].lower()
    radius_km = params["radius"]

    matched: list[dict[str, Any]] = []

    for hosp in all_hospitals:
        # Emergency mode strictly requires Emergency service
        if params["emergency"] and not hosp["has_emergency"]:
            continue

        # Service filter
        if svc_lower and not any(svc_lower == s.lower() or svc_lower in s.lower() for s in hosp["services"]):
            continue

        # Facility filter (exclude facilities explicitly marked Unavailable when searching required facility)
        if fac_lower:
            fac_matches = [
                f
                for f in hosp["facilities"]
                if (fac_lower == f["facility_name"].lower() or fac_lower in f["facility_name"].lower())
                and f["status"] != "Unavailable"
            ]
            if not fac_matches:
                continue

        # Compute distance if coordinates exist on both origin and hospital
        distance_km: Optional[float] = None
        if (
            ref_lat is not None
            and ref_lng is not None
            and hosp["latitude"] is not None
            and hosp["longitude"] is not None
        ):
            distance_km = haversine_km(ref_lat, ref_lng, hosp["latitude"], hosp["longitude"])

        # Area & Radius filtering
        if radius_km is not None:
            # Radius requires a reference origin; if user gave neither GPS nor known area, fallback to Bengaluru center
            if ref_lat is None or ref_lng is None:
                c_lat, c_lng = BENGALURU_AREA_COORDS["bengaluru"]
                origin_label = "Bengaluru city center"
                if hosp["latitude"] is not None and hosp["longitude"] is not None:
                    distance_km = haversine_km(c_lat, c_lng, hosp["latitude"], hosp["longitude"])
            if distance_km is None or distance_km > radius_km:
                continue
        elif area_lower:
            haystack_area = f"{hosp.get('area') or ''} {hosp.get('address') or ''} {hosp.get('city') or ''}".lower()
            if area_lower not in haystack_area:
                continue

        # Keyword search across name, area, address, services, facilities, ownership
        relevance_score = 0
        if q_lower:
            name_l = (hosp.get("name") or "").lower()
            area_l = (hosp.get("area") or "").lower()
            addr_l = (hosp.get("address") or "").lower()
            svcs_l = " ".join(hosp["services"]).lower()
            facs_l = " ".join(hosp["facility_names"]).lower()
            own_l = (hosp.get("ownership_type") or "").lower()
            combined = f"{name_l} {area_l} {addr_l} {svcs_l} {facs_l} {own_l}"
            tokens = [t for t in q_lower.split() if t]
            if not all(tok in combined for tok in tokens):
                continue
            if q_lower in name_l:
                relevance_score += 50
            if q_lower in area_l:
                relevance_score += 30
            if q_lower in svcs_l or q_lower in facs_l:
                relevance_score += 25

        if hosp["verification_status"] == "Verified":
            relevance_score += 20
        if hosp["has_hospital_reported"]:
            relevance_score += 10
        if hosp["has_emergency"] and params["emergency"]:
            relevance_score += 15

        enriched = dict(hosp)
        enriched["distance_km"] = distance_km
        enriched["relevance_score"] = relevance_score
        matched.append(enriched)

    # Step 6: Sort by relevance, proximity, verification, or name
    if params["emergency"] or params["sort"] == "distance":
        matched.sort(
            key=lambda h: (
                0 if h["distance_km"] is not None else 1,
                h["distance_km"] if h["distance_km"] is not None else 9999.0,
                0 if h["verification_status"] == "Verified" else 1,
                h["name"].lower(),
            )
        )
    elif params["sort"] == "name":
        matched.sort(key=lambda h: h["name"].lower())
    elif params["sort"] == "verified":
        matched.sort(
            key=lambda h: (
                0 if h["verification_status"] == "Verified" else 1,
                -h["relevance_score"],
                h["name"].lower(),
            )
        )
    else:
        matched.sort(
            key=lambda h: (
                -h["relevance_score"],
                h["distance_km"] if h["distance_km"] is not None else 9999.0,
                h["name"].lower(),
            )
        )

    if log_query and any([params["q"], params["area"], params["service"], params["facility"], params["emergency"]]):
        conn.execute(
            """
            INSERT INTO search_logs (query, area, service, facility, emergency_mode, results_count)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                params["q"] or None,
                params["area"] or None,
                params["service"] or None,
                params["facility"] or None,
                1 if params["emergency"] else 0,
                len(matched),
            ),
        )
        conn.commit()

    return {
        "hospitals": matched,
        "count": len(matched),
        "filters": params,
        "origin": {
            "lat": ref_lat,
            "lng": ref_lng,
            "label": origin_label,
        },
    }
