"""Public User Portal routes and JSON search/map APIs."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
    session,
    url_for,
)

from database.db import get_db
from models.hospital_model import (
    fetch_public_hospitals,
    get_hospital_by_id,
    get_hospitals_by_ids,
    list_all_facilities,
    list_all_services,
    list_distinct_areas,
)
from services.map_service import (
    build_directions_url,
    build_map_markers,
    build_osm_directions_url,
)
from services.search_service import search_hospitals

user_bp = Blueprint("user", __name__)


def _map_config() -> dict[str, Any]:
    return {
        "tileUrl": current_app.config["MAP_TILE_URL"],
        "attribution": current_app.config["MAP_ATTRIBUTION"],
        "defaultLat": current_app.config["DEFAULT_CENTER_LAT"],
        "defaultLng": current_app.config["DEFAULT_CENTER_LNG"],
    }


@user_bp.route("/")
def home() -> Any:
    db = get_db()
    services = list_all_services(db)
    facilities = list_all_facilities(db)
    areas = list_distinct_areas(db)
    featured = fetch_public_hospitals(db)[:6]
    total_public = len(fetch_public_hospitals(db))
    return render_template(
        "user/home.html",
        services=services,
        facilities=facilities,
        areas=areas,
        featured_hospitals=featured,
        total_public=total_public,
    )


@user_bp.route("/search")
def search() -> Any:
    db = get_db()
    result = search_hospitals(db, request.args.to_dict(flat=True), emergency_only=False, log_query=True)
    origin = result["origin"]
    markers = build_map_markers(result["hospitals"], origin["lat"], origin["lng"])

    for h in result["hospitals"]:
        h["directions_url"] = build_directions_url(h, origin["lat"], origin["lng"])

    # Remember search filter state for seamless return from hospital detail or compare views
    clean_query = {
        k: v
        for k, v in result["filters"].items()
        if v not in ("", None, False) and not (k == "sort" and v == "relevance") and not (k == "view" and v == "split")
    }
    session["last_search_qs"] = urlencode(clean_query)

    return render_template(
        "user/search.html",
        hospitals=result["hospitals"],
        count=result["count"],
        filters=result["filters"],
        origin=origin,
        markers=markers,
        services=list_all_services(db),
        facilities=list_all_facilities(db),
        areas=list_distinct_areas(db),
        map_config=_map_config(),
    )


@user_bp.route("/hospitals/<int:hospital_id>")
def hospital_detail(hospital_id: int) -> Any:
    db = get_db()
    hospital = get_hospital_by_id(db, hospital_id, include_pending=False)
    if not hospital:
        abort(404, description="The requested hospital record was not found.")

    hospital["directions_url"] = build_directions_url(hospital)
    hospital["osm_url"] = build_osm_directions_url(hospital)
    markers = build_map_markers([hospital])

    last_qs = session.get("last_search_qs", "")
    back_url = f"{url_for('user.search')}?{last_qs}" if last_qs else url_for("user.search")

    return render_template(
        "user/hospital_detail.html",
        hospital=hospital,
        markers=markers,
        back_url=back_url,
        map_config=_map_config(),
    )


@user_bp.route("/compare")
def compare() -> Any:
    db = get_db()
    raw_ids = request.args.get("ids", "")
    parsed_ids: list[int] = []
    for part in raw_ids.split(","):
        part = part.strip()
        if part.isdigit():
            hid = int(part)
            if hid not in parsed_ids:
                parsed_ids.append(hid)
    parsed_ids = parsed_ids[:4]

    compared_hospitals = get_hospitals_by_ids(db, parsed_ids)
    for h in compared_hospitals:
        h["directions_url"] = build_directions_url(h)
        h["facility_lookup"] = {f["facility_name"]: f for f in h["facilities"]}

    all_public = fetch_public_hospitals(db)
    all_services = sorted({s for h in compared_hospitals for s in h["services"]})
    all_facilities = sorted({f["facility_name"] for h in compared_hospitals for f in h["facilities"]})

    last_qs = session.get("last_search_qs", "")
    back_url = f"{url_for('user.search')}?{last_qs}" if last_qs else url_for("user.search")

    return render_template(
        "user/compare.html",
        compared_hospitals=compared_hospitals,
        selected_ids=parsed_ids,
        all_hospitals=all_public,
        all_services=all_services,
        all_facilities=all_facilities,
        back_url=back_url,
    )


@user_bp.route("/emergency")
def emergency() -> Any:
    db = get_db()
    result = search_hospitals(db, request.args.to_dict(flat=True), emergency_only=True, log_query=True)
    origin = result["origin"]
    markers = build_map_markers(result["hospitals"], origin["lat"], origin["lng"])
    for h in result["hospitals"]:
        h["directions_url"] = build_directions_url(h, origin["lat"], origin["lng"])

    return render_template(
        "user/emergency.html",
        hospitals=result["hospitals"],
        count=result["count"],
        filters=result["filters"],
        origin=origin,
        markers=markers,
        areas=list_distinct_areas(db),
        facilities=list_all_facilities(db),
        map_config=_map_config(),
    )


@user_bp.route("/about")
def about() -> Any:
    return render_template("user/about.html")


# ---------------------------------------------------------------------------
# JSON REST APIs (for frontend dynamic search, map refresh & automated tests)
# ---------------------------------------------------------------------------


@user_bp.route("/api/hospitals")
def api_hospitals() -> Any:
    db = get_db()
    result = search_hospitals(db, request.args.to_dict(flat=True), emergency_only=False, log_query=False)
    origin = result["origin"]
    markers = build_map_markers(result["hospitals"], origin["lat"], origin["lng"])
    for h in result["hospitals"]:
        h["directions_url"] = build_directions_url(h, origin["lat"], origin["lng"])
    return jsonify(
        {
            "status": "ok",
            "count": result["count"],
            "filters": result["filters"],
            "origin": origin,
            "hospitals": result["hospitals"],
            "markers": markers,
        }
    )


@user_bp.route("/api/hospitals/<int:hospital_id>")
def api_hospital_detail(hospital_id: int) -> Any:
    db = get_db()
    hospital = get_hospital_by_id(db, hospital_id, include_pending=False)
    if not hospital:
        return jsonify({"status": "error", "message": "Hospital not found"}), 404
    hospital["directions_url"] = build_directions_url(hospital)
    return jsonify({"status": "ok", "hospital": hospital})


@user_bp.route("/api/meta")
def api_meta() -> Any:
    db = get_db()
    return jsonify(
        {
            "status": "ok",
            "areas": list_distinct_areas(db),
            "services": [s["service_name"] for s in list_all_services(db)],
            "facilities": [f["facility_name"] for f in list_all_facilities(db)],
        }
    )
