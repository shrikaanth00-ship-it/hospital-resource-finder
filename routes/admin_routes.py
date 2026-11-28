"""Administrator Portal routes: verification, moderation, catalog management, and reports."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from flask import (
    Blueprint,
    Response,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database.db import get_db
from models.hospital_model import (
    get_admin_dashboard_data,
    list_all_facilities,
    list_all_services,
)
from models.user_model import get_recent_audit_logs, log_audit, utc_now_iso
from routes.auth_routes import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@admin_required
def dashboard() -> Any:
    db = get_db()
    active_tab = request.args.get("tab", "overview")
    data = get_admin_dashboard_data(db)
    return render_template(
        "admin/dashboard.html",
        metrics=data["metrics"],
        hospitals=data["hospitals"],
        requests=data["requests"],
        recent_updates=data["recent_updates"],
        services=list_all_services(db),
        facilities=list_all_facilities(db),
        audit_logs=get_recent_audit_logs(db, limit=30),
        active_tab=active_tab,
    )


@admin_bp.route("/hospitals/<int:hospital_id>/verify", methods=["POST"])
@admin_required
def verify_hospital(hospital_id: int) -> Any:
    db = get_db()
    new_status = (request.form.get("verification_status") or "").strip()
    if new_status not in {"Verified", "Needs verification", "Rejected"}:
        flash("Invalid verification status.", "danger")
        return redirect(url_for("admin.dashboard", tab="verify")), 400

    hosp = db.execute("SELECT * FROM hospitals WHERE hospital_id = ?", (hospital_id,)).fetchone()
    if not hosp:
        flash("Hospital record not found.", "danger")
        return redirect(url_for("admin.dashboard", tab="verify")), 404

    now = utc_now_iso()
    last_ver = now[:10] if new_status == "Verified" else hosp["last_verified"]
    db.execute(
        """
        UPDATE hospitals
        SET verification_status = ?, last_verified = ?, last_updated = ?
        WHERE hospital_id = ?
        """,
        (new_status, last_ver, now, hospital_id),
    )
    if new_status == "Verified":
        db.execute(
            "UPDATE hospital_users SET approval_status = 'Approved' WHERE hospital_id = ?",
            (hospital_id,),
        )
    elif new_status == "Rejected":
        db.execute(
            "UPDATE hospital_users SET approval_status = 'Rejected' WHERE hospital_id = ?",
            (hospital_id,),
        )

    log_audit(
        db,
        int(session["user_id"]),
        "HOSPITAL_VERIFICATION_CHANGED",
        "hospital",
        hospital_id,
        f"{hosp['name']} -> {new_status}",
    )
    db.commit()
    flash(f"Updated '{hosp['name']}' status to {new_status}.", "success")
    return redirect(url_for("admin.dashboard", tab="verify"))


@admin_bp.route("/requests/<int:request_id>/review", methods=["POST"])
@admin_required
def review_request(request_id: int) -> Any:
    db = get_db()
    decision = (request.form.get("decision") or "").strip()
    if decision not in {"Approved", "Rejected"}:
        flash("Decision must be Approved or Rejected.", "danger")
        return redirect(url_for("admin.dashboard")), 400

    req_row = db.execute(
        "SELECT * FROM hospital_requests WHERE request_id = ?", (request_id,)
    ).fetchone()
    if not req_row:
        flash("Moderation request not found.", "danger")
        return redirect(url_for("admin.dashboard")), 404

    now = utc_now_iso()
    admin_id = int(session["user_id"])
    db.execute(
        """
        UPDATE hospital_requests
        SET status = ?, reviewed_by = ?, reviewed_at = ?
        WHERE request_id = ?
        """,
        (decision, admin_id, now, request_id),
    )

    # Apply side effects when approved
    hospital_id = req_row["hospital_id"]
    if hospital_id:
        try:
            payload = json.loads(req_row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            payload = {}

        if decision == "Approved":
            if req_row["request_type"] == "Hospital Registration":
                db.execute(
                    "UPDATE hospitals SET verification_status = 'Verified', last_verified = ?, last_updated = ? WHERE hospital_id = ?",
                    (now[:10], now, hospital_id),
                )
                db.execute(
                    "UPDATE hospital_users SET approval_status = 'Approved' WHERE hospital_id = ?",
                    (hospital_id,),
                )
            elif "phone" in payload and payload["phone"]:
                db.execute(
                    "UPDATE hospitals SET phone = COALESCE(phone, ?), verification_status = 'Verified', last_verified = ?, last_updated = ? WHERE hospital_id = ?",
                    (payload["phone"], now[:10], now, hospital_id),
                )
        elif decision == "Rejected" and req_row["request_type"] == "Hospital Registration":
            db.execute(
                "UPDATE hospitals SET verification_status = 'Rejected', last_updated = ? WHERE hospital_id = ?",
                (now, hospital_id),
            )
            db.execute(
                "UPDATE hospital_users SET approval_status = 'Rejected' WHERE hospital_id = ?",
                (hospital_id,),
            )

    log_audit(
        db,
        admin_id,
        f"REQUEST_{decision.upper()}",
        "hospital_request",
        request_id,
        f"{req_row['hospital_name']} ({req_row['request_type']})",
    )
    db.commit()
    flash(f"Request #{request_id} marked as {decision}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/hospitals/add", methods=["POST"])
@admin_required
def add_hospital() -> Any:
    db = get_db()
    name = (request.form.get("name") or "").strip()
    area = (request.form.get("area") or "").strip()
    address = (request.form.get("address") or "").strip() or None
    phone = (request.form.get("phone") or "").strip() or None
    ownership_type = (request.form.get("ownership_type") or "Needs verification").strip()
    verification_status = (request.form.get("verification_status") or "Needs verification").strip()

    raw_lat = (request.form.get("latitude") or "").strip()
    raw_lng = (request.form.get("longitude") or "").strip()
    lat = lng = None
    if raw_lat and raw_lng:
        try:
            lat_f, lng_f = float(raw_lat), float(raw_lng)
            if -90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0:
                lat, lng = round(lat_f, 6), round(lng_f, 6)
        except ValueError:
            pass

    if not name or not area:
        flash("Hospital name and Bengaluru locality are required.", "danger")
        return redirect(url_for("admin.dashboard", tab="hospitals")), 400

    dup = db.execute(
        "SELECT hospital_id FROM hospitals WHERE LOWER(name) = LOWER(?) AND LOWER(area) = LOWER(?)",
        (name, area),
    ).fetchone()
    if dup:
        flash("Duplicate prevented: a hospital with this name and area already exists.", "warning")
        return redirect(url_for("admin.dashboard", tab="hospitals")), 409

    if verification_status == "Verified" and (not phone or lat is None or lng is None):
        verification_status = "Needs verification"

    now = utc_now_iso()
    cur = db.execute(
        """
        INSERT INTO hospitals (
            name, address, area, city, phone, latitude, longitude,
            ownership_type, verification_status, source_info, last_verified, last_updated
        ) VALUES (?, ?, ?, 'Bengaluru', ?, ?, ?, ?, ?, 'Admin Console', ?, ?)
        """,
        (
            name,
            address,
            area,
            phone,
            lat,
            lng,
            ownership_type,
            verification_status,
            now[:10] if verification_status == "Verified" else None,
            now,
        ),
    )
    log_audit(
        db,
        int(session["user_id"]),
        "HOSPITAL_ADDED_BY_ADMIN",
        "hospital",
        int(cur.lastrowid),
        f"Added {name} ({area})",
    )
    db.commit()
    flash(f"Added '{name}' to the hospital directory.", "success")
    return redirect(url_for("admin.dashboard", tab="hospitals"))


@admin_bp.route("/catalog/service", methods=["POST"])
@admin_required
def add_service() -> Any:
    db = get_db()
    service_name = (request.form.get("service_name") or "").strip()
    if not service_name:
        flash("Service name is required.", "danger")
        return redirect(url_for("admin.dashboard", tab="catalog")), 400
    db.execute("INSERT OR IGNORE INTO services (service_name) VALUES (?)", (service_name,))
    log_audit(db, int(session["user_id"]), "SERVICE_ADDED", "service", service_name, service_name)
    db.commit()
    flash(f"Service '{service_name}' saved in catalog.", "success")
    return redirect(url_for("admin.dashboard", tab="catalog"))


@admin_bp.route("/catalog/facility", methods=["POST"])
@admin_required
def add_facility() -> Any:
    db = get_db()
    facility_name = (request.form.get("facility_name") or "").strip()
    if not facility_name:
        flash("Facility name is required.", "danger")
        return redirect(url_for("admin.dashboard", tab="catalog")), 400
    db.execute("INSERT OR IGNORE INTO facilities (facility_name) VALUES (?)", (facility_name,))
    log_audit(db, int(session["user_id"]), "FACILITY_ADDED", "facility", facility_name, facility_name)
    db.commit()
    flash(f"Facility '{facility_name}' saved in catalog.", "success")
    return redirect(url_for("admin.dashboard", tab="catalog"))


@admin_bp.route("/report")
@admin_required
def export_report() -> Response:
    db = get_db()
    rows = db.execute(
        """
        SELECT hospital_id, name, area, city, phone, ownership_type,
               verification_status, latitude, longitude, source_info, last_verified, last_updated
        FROM hospitals
        ORDER BY hospital_id ASC
        """
    ).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "hospital_id",
            "name",
            "area",
            "city",
            "phone",
            "ownership_type",
            "verification_status",
            "latitude",
            "longitude",
            "source_info",
            "last_verified",
            "last_updated",
        ]
    )
    for r in rows:
        writer.writerow([r[col] for col in r.keys()])

    log_audit(
        db,
        int(session["user_id"]),
        "ADMIN_REPORT_EXPORTED",
        "report",
        "csv",
        f"Exported {len(rows)} hospital records",
    )
    db.commit()

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=bengaluru_hospitals_audit_report.csv"},
    )
