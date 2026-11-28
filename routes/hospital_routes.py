"""Authenticated Hospital Staff Portal routes with strict per-hospital data isolation."""

from __future__ import annotations

import re
from typing import Any

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database.db import get_db
from models.hospital_model import (
    ALLOWED_OWNERSHIP_TYPES,
    ALLOWED_RESOURCE_STATUSES,
    get_hospital_by_id,
    list_all_facilities,
    list_all_services,
    sync_hospital_services_and_facilities,
    update_hospital_facility_status,
    update_hospital_profile,
)
from models.user_model import get_staff_hospital_id, log_audit
from routes.auth_routes import hospital_required

hospital_bp = Blueprint("hospital", __name__, url_prefix="/hospital")

PHONE_RE = re.compile(r"^[0-9+\-\s()]{6,25}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _resolve_isolated_hospital_id() -> int:
    """Resolve the single hospital owned by the logged-in staff user and reject cross-tenant tampering."""
    db = get_db()
    user_id = int(session["user_id"])
    own_hospital_id = get_staff_hospital_id(db, user_id)
    if not own_hospital_id:
        abort(403, description="No approved hospital is linked to this staff account.")

    # Explicit cross-tenant guard: if caller supplies a hospital_id parameter, it MUST match own_hospital_id
    target_param = request.values.get("hospital_id")
    if target_param is not None and str(target_param).strip() != "":
        if not str(target_param).isdigit() or int(target_param) != own_hospital_id:
            log_audit(
                db,
                user_id,
                "ISOLATION_VIOLATION_BLOCKED",
                "hospital",
                target_param,
                f"Staff of hospital {own_hospital_id} attempted action on hospital {target_param}",
            )
            db.commit()
            abort(403, description="Cross-hospital modification is strictly prohibited.")

    return own_hospital_id


@hospital_bp.route("/dashboard")
@hospital_required
def dashboard() -> Any:
    db = get_db()
    hospital_id = _resolve_isolated_hospital_id()
    hospital = get_hospital_by_id(db, hospital_id, include_pending=True)
    if not hospital:
        abort(404, description="Assigned hospital record not found.")

    active_tab = request.args.get("tab", "overview")
    all_services = list_all_services(db)
    all_facilities = list_all_facilities(db)

    # Key resource summary cards (ICU, Ambulance, Blood Bank, plus all hospital facilities)
    fac_by_name = {f["facility_name"].lower(): f for f in hospital["facilities"]}
    key_cards = [
        {
            "label": "ICU Status",
            "facility_name": "ICU",
            "icon": "bed",
            "record": fac_by_name.get("icu"),
        },
        {
            "label": "Ambulance",
            "facility_name": "Ambulance",
            "icon": "ambulance",
            "record": fac_by_name.get("ambulance"),
        },
        {
            "label": "Blood Bank",
            "facility_name": "Blood Bank",
            "icon": "droplet",
            "record": fac_by_name.get("blood bank"),
        },
    ]

    hospital_audit = [
        dict(r)
        for r in db.execute(
            """
            SELECT a.*, u.name AS actor_name
            FROM audit_log a
            LEFT JOIN users u ON u.user_id = a.actor_id
            WHERE (a.entity_type = 'hospital' AND a.entity_id = ?)
               OR (a.entity_type = 'hospital_facility' AND a.entity_id LIKE ?)
            ORDER BY a.timestamp DESC
            LIMIT 15
            """,
            (str(hospital_id), f"{hospital_id}:%"),
        ).fetchall()
    ]

    return render_template(
        "hospital/dashboard.html",
        hospital=hospital,
        key_cards=key_cards,
        all_services=all_services,
        all_facilities=all_facilities,
        allowed_statuses=["Available", "Limited", "Unavailable", "Needs verification"],
        ownership_types=sorted(ALLOWED_OWNERSHIP_TYPES),
        hospital_audit=hospital_audit,
        active_tab=active_tab,
    )


@hospital_bp.route("/resources/update", methods=["POST"])
@hospital_required
def update_resource() -> Any:
    db = get_db()
    hospital_id = _resolve_isolated_hospital_id()
    facility_name = (request.form.get("facility_name") or "").strip()
    status = (request.form.get("status") or "").strip()
    notes = (request.form.get("notes") or "").strip()

    if status not in ALLOWED_RESOURCE_STATUSES:
        flash("Please select a valid resource status.", "danger")
        return redirect(url_for("hospital.dashboard", tab="resources")), 400
    if not facility_name:
        flash("Please select a facility to update.", "danger")
        return redirect(url_for("hospital.dashboard", tab="resources")), 400

    updated = update_hospital_facility_status(
        db,
        hospital_id=hospital_id,
        facility_name=facility_name,
        status=status,
        notes=notes,
        actor_user_id=int(session["user_id"]),
    )
    flash(
        f"Updated {updated['facility_name']} status to '{updated['status']}' (timestamp recorded).",
        "success",
    )
    return redirect(url_for("hospital.dashboard", tab="resources"))


@hospital_bp.route("/services/update", methods=["POST"])
@hospital_required
def update_services_facilities() -> Any:
    db = get_db()
    hospital_id = _resolve_isolated_hospital_id()
    service_ids = [int(x) for x in request.form.getlist("service_ids") if x.isdigit()]
    facility_ids = [int(x) for x in request.form.getlist("facility_ids") if x.isdigit()]

    sync_hospital_services_and_facilities(
        db,
        hospital_id=hospital_id,
        service_ids=service_ids,
        facility_ids=facility_ids,
        actor_user_id=int(session["user_id"]),
    )
    flash("Hospital medical services and facilities list updated.", "success")
    return redirect(url_for("hospital.dashboard", tab="services"))


@hospital_bp.route("/profile/update", methods=["POST"])
@hospital_required
def update_profile() -> Any:
    db = get_db()
    hospital_id = _resolve_isolated_hospital_id()

    address = (request.form.get("address") or "").strip()
    area = (request.form.get("area") or "").strip()
    pincode = (request.form.get("pincode") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip()
    website = (request.form.get("website") or "").strip()
    description = (request.form.get("description") or "").strip()
    ownership_type = (request.form.get("ownership_type") or "").strip()

    errors: list[str] = []
    if not area:
        errors.append("Locality / Area cannot be blank.")
    if phone and not PHONE_RE.match(phone):
        errors.append("Phone number contains invalid characters.")
    if email and not EMAIL_RE.match(email):
        errors.append("Please enter a valid contact email address.")
    if website and not (website.startswith("http://") or website.startswith("https://")):
        errors.append("Website URL must start with http:// or https://.")

    if errors:
        for e in errors:
            flash(e, "danger")
        return redirect(url_for("hospital.dashboard", tab="profile")), 400

    update_hospital_profile(
        db,
        hospital_id=hospital_id,
        address=address,
        area=area,
        pincode=pincode,
        phone=phone,
        email=email,
        website=website,
        description=description,
        ownership_type=ownership_type,
        actor_user_id=int(session["user_id"]),
    )
    flash("Hospital profile saved and timestamped.", "success")
    return redirect(url_for("hospital.dashboard", tab="profile"))
