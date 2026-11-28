"""Authentication routes, RBAC decorators, and hospital registration flow."""

from __future__ import annotations

import json
import re
from functools import wraps
from typing import Any, Callable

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
from models.user_model import (
    authenticate_user,
    create_hospital_staff_registration,
    get_staff_hospital_id,
    get_user_by_email,
    log_audit,
    utc_now_iso,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("user_id"):
            flash("Please sign in to access this portal.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def hospital_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("user_id"):
            flash("Please sign in with an authorized Hospital Staff account.", "warning")
            return redirect(url_for("auth.login", role="hospital", next=request.path))
        if session.get("role") != "hospital_staff":
            abort(403, description="Access restricted to authorized hospital staff accounts.")
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("user_id"):
            flash("Please sign in with an Administrator account.", "warning")
            return redirect(url_for("auth.login", role="admin", next=request.path))
        if session.get("role") != "admin":
            abort(403, description="Access restricted to platform administrators.")
        return view(*args, **kwargs)

    return wrapped


@auth_bp.route("/login", methods=["GET", "POST"])
def login() -> Any:
    if session.get("user_id"):
        if session.get("role") == "admin":
            return redirect(url_for("admin.dashboard"))
        if session.get("role") == "hospital_staff":
            return redirect(url_for("hospital.dashboard"))

    selected_portal = request.args.get("role", "hospital")
    if request.method == "POST":
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        db = get_db()

        if not email or not password:
            flash("Email and password are required.", "danger")
            return render_template("auth/login.html", selected_portal=selected_portal), 400

        auth_user = authenticate_user(db, email, password)
        if not auth_user:
            log_audit(db, None, "LOGIN_FAILED", "auth", email, "Invalid credentials")
            db.commit()
            flash("Invalid email or password. Please verify your credentials.", "danger")
            return render_template("auth/login.html", selected_portal=selected_portal), 401

        if auth_user["role"] == "hospital_staff" and auth_user["approval_status"] != "Approved":
            flash(
                "Your hospital staff account is awaiting administrator verification.",
                "warning",
            )
            return render_template("auth/login.html", selected_portal="hospital"), 403

        # Regenerate session state cleanly while preserving csrf_token
        csrf_token = session.get("csrf_token")
        session.clear()
        if csrf_token:
            session["csrf_token"] = csrf_token
        session["user_id"] = auth_user["user_id"]
        session["user_name"] = auth_user["name"]
        session["user_email"] = auth_user["email"]
        session["role"] = auth_user["role"]
        session["hospital_id"] = auth_user.get("hospital_id")
        session["hospital_name"] = auth_user.get("hospital_name")

        log_audit(
            db,
            auth_user["user_id"],
            "LOGIN_SUCCESS",
            "user",
            auth_user["user_id"],
            f"Signed in as {auth_user['role']}",
        )
        db.commit()

        flash(f"Welcome back, {auth_user['name']}!", "success")
        if auth_user["role"] == "admin":
            return redirect(url_for("admin.dashboard"))
        return redirect(url_for("hospital.dashboard"))

    return render_template("auth/login.html", selected_portal=selected_portal)


@auth_bp.route("/register-hospital", methods=["GET", "POST"])
def register_hospital() -> Any:
    if request.method == "POST":
        staff_name = (request.form.get("staff_name") or "").strip()
        staff_email = (request.form.get("staff_email") or "").strip().lower()
        password = request.form.get("password") or ""
        hospital_name = (request.form.get("hospital_name") or "").strip()
        area = (request.form.get("area") or "").strip()
        address = (request.form.get("address") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        ownership_type = (request.form.get("ownership_type") or "Private").strip()

        errors: list[str] = []
        if len(staff_name) < 2:
            errors.append("Staff contact name is required.")
        if not EMAIL_RE.match(staff_email):
            errors.append("A valid official email address is required.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if len(hospital_name) < 3:
            errors.append("Hospital name is required.")
        if len(area) < 2:
            errors.append("Bengaluru locality / area is required.")

        db = get_db()
        if staff_email and get_user_by_email(db, staff_email):
            errors.append("An account with this email already exists.")

        dup_hosp = db.execute(
            "SELECT hospital_id FROM hospitals WHERE LOWER(name) = LOWER(?) AND LOWER(area) = LOWER(?)",
            (hospital_name, area),
        ).fetchone()
        if dup_hosp:
            errors.append("A hospital with this name and area is already registered in the directory.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("auth/register_hospital.html"), 400

        user_id, hospital_id = create_hospital_staff_registration(
            db,
            staff_name=staff_name,
            staff_email=staff_email,
            password=password,
            hospital_name=hospital_name,
            area=area,
            address=address,
            phone=phone,
            ownership_type=ownership_type,
        )
        now = utc_now_iso()
        db.execute(
            """
            INSERT INTO hospital_requests
                (hospital_id, hospital_name, submitted_by, request_type, payload_json, status, created_at)
            VALUES (?, ?, ?, 'Hospital Registration', ?, 'Pending', ?)
            """,
            (
                hospital_id,
                hospital_name,
                user_id,
                json.dumps(
                    {
                        "staff_name": staff_name,
                        "staff_email": staff_email,
                        "area": area,
                        "phone": phone,
                        "ownership_type": ownership_type,
                    }
                ),
                now,
            ),
        )
        log_audit(
            db,
            user_id,
            "HOSPITAL_REGISTRATION_SUBMITTED",
            "hospital",
            hospital_id,
            f"Submitted registration for {hospital_name} ({area})",
        )
        db.commit()
        flash(
            "Registration submitted! An administrator will verify your hospital and activate staff access.",
            "success",
        )
        return redirect(url_for("auth.login", role="hospital"))

    return render_template("auth/register_hospital.html")


@auth_bp.route("/logout", methods=["POST"])
def logout() -> Any:
    user_id = session.get("user_id")
    if user_id:
        db = get_db()
        log_audit(db, user_id, "LOGOUT", "user", user_id, "User signed out")
        db.commit()
    csrf_token = session.get("csrf_token")
    session.clear()
    if csrf_token:
        session["csrf_token"] = csrf_token
    flash("You have been signed out.", "info")
    return redirect(url_for("user.home"))
