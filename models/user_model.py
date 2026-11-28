"""User authentication, hospital ownership mapping, and audit trail queries."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from werkzeug.security import check_password_hash, generate_password_hash


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_audit(
    conn: sqlite3.Connection,
    actor_id: Optional[int],
    action: str,
    entity_type: str,
    entity_id: str | int | None,
    details: str = "",
) -> None:
    """Append an immutable audit log entry."""
    conn.execute(
        """
        INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details, timestamp)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            actor_id,
            action,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            details,
            utc_now_iso(),
        ),
    )


def get_user_by_email(conn: sqlite3.Connection, email: str) -> Optional[dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM users WHERE LOWER(email) = LOWER(?) AND is_active = 1",
        (email.strip(),),
    ).fetchone()
    return dict(row) if row else None


def get_user_by_id(conn: sqlite3.Connection, user_id: int) -> Optional[dict[str, Any]]:
    row = conn.execute(
        "SELECT user_id, name, email, role, is_active, created_at FROM users WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def authenticate_user(
    conn: sqlite3.Connection, email: str, password: str
) -> Optional[dict[str, Any]]:
    """Verify email + hashed password and attach hospital mapping if hospital_staff."""
    user = get_user_by_email(conn, email)
    if not user or not check_password_hash(user["password_hash"], password):
        return None

    result = {
        "user_id": user["user_id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "hospital_id": None,
        "approval_status": None,
    }
    if user["role"] == "hospital_staff":
        mapping = conn.execute(
            """
            SELECT hu.hospital_id, hu.approval_status, h.name AS hospital_name
            FROM hospital_users hu
            JOIN hospitals h ON h.hospital_id = hu.hospital_id
            WHERE hu.user_id = ?
            LIMIT 1
            """,
            (user["user_id"],),
        ).fetchone()
        if mapping:
            result["hospital_id"] = mapping["hospital_id"]
            result["approval_status"] = mapping["approval_status"]
            result["hospital_name"] = mapping["hospital_name"]
    return result


def get_staff_hospital_id(conn: sqlite3.Connection, user_id: int) -> Optional[int]:
    """Return the approved hospital_id linked to a hospital_staff user."""
    row = conn.execute(
        """
        SELECT hospital_id
        FROM hospital_users
        WHERE user_id = ? AND approval_status = 'Approved'
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    return int(row["hospital_id"]) if row else None


def create_hospital_staff_registration(
    conn: sqlite3.Connection,
    *,
    staff_name: str,
    staff_email: str,
    password: str,
    hospital_name: str,
    area: str,
    address: str,
    phone: str,
    ownership_type: str,
) -> tuple[int, int]:
    """Register a pending hospital + staff account into the Admin moderation queue."""
    now = utc_now_iso()
    cur_user = conn.execute(
        "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'hospital_staff', ?)",
        (staff_name.strip(), staff_email.strip().lower(), generate_password_hash(password), now),
    )
    user_id = int(cur_user.lastrowid)

    cur_hosp = conn.execute(
        """
        INSERT INTO hospitals (
            name, address, area, city, phone, ownership_type,
            verification_status, source_info, source_notes, last_updated, created_at
        ) VALUES (?, ?, ?, 'Bengaluru', ?, ?, 'Pending', 'Hospital Portal Registration',
                  'Pending administrator verification before public verified badge.', ?, ?)
        """,
        (
            hospital_name.strip(),
            address.strip() or None,
            area.strip(),
            phone.strip() or None,
            ownership_type.strip() or "Needs verification",
            now,
            now,
        ),
    )
    hospital_id = int(cur_hosp.lastrowid)

    conn.execute(
        "INSERT INTO hospital_users (user_id, hospital_id, approval_status) VALUES (?, ?, 'Pending')",
        (user_id, hospital_id),
    )
    return user_id, hospital_id


def get_recent_audit_logs(conn: sqlite3.Connection, limit: int = 25) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT a.*, u.name AS actor_name, u.role AS actor_role
        FROM audit_log a
        LEFT JOIN users u ON u.user_id = a.actor_id
        ORDER BY a.timestamp DESC, a.log_id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]
