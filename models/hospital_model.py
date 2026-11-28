"""Hospital, service, facility, resource update, and admin moderation queries."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from models.user_model import log_audit


ALLOWED_RESOURCE_STATUSES = {"Available", "Limited", "Unavailable", "Needs verification", "Listed"}
ALLOWED_OWNERSHIP_TYPES = {
    "Government",
    "Private",
    "Charitable / Trust",
    "Private / Trust",
    "Needs verification",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_all_services(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT service_id, service_name FROM services ORDER BY service_name").fetchall()
    return [dict(r) for r in rows]


def list_all_facilities(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT facility_id, facility_name FROM facilities ORDER BY facility_name").fetchall()
    return [dict(r) for r in rows]


def list_distinct_areas(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT area
        FROM hospitals
        WHERE verification_status != 'Rejected'
          AND area IS NOT NULL
          AND area != 'Needs verification'
        ORDER BY area
        """
    ).fetchall()
    return [r["area"] for r in rows]


def _attach_relations(
    conn: sqlite3.Connection, hospitals: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Batch-load services and facilities for a list of hospital dicts."""
    if not hospitals:
        return []
    ids = [h["hospital_id"] for h in hospitals]
    placeholders = ",".join("?" for _ in ids)

    svc_rows = conn.execute(
        f"""
        SELECT hs.hospital_id, s.service_id, s.service_name
        FROM hospital_services hs
        JOIN services s ON s.service_id = hs.service_id
        WHERE hs.hospital_id IN ({placeholders})
        ORDER BY s.service_name
        """,
        ids,
    ).fetchall()

    fac_rows = conn.execute(
        f"""
        SELECT hf.hospital_id, f.facility_id, f.facility_name,
               hf.status, hf.source_type, hf.notes, hf.last_updated
        FROM hospital_facilities hf
        JOIN facilities f ON f.facility_id = hf.facility_id
        WHERE hf.hospital_id IN ({placeholders})
        ORDER BY f.facility_name
        """,
        ids,
    ).fetchall()

    svc_map: dict[int, list[str]] = {hid: [] for hid in ids}
    fac_map: dict[int, list[dict[str, Any]]] = {hid: [] for hid in ids}

    for r in svc_rows:
        svc_map[r["hospital_id"]].append(r["service_name"])
    for r in fac_rows:
        fac_map[r["hospital_id"]].append(dict(r))

    for h in hospitals:
        hid = h["hospital_id"]
        h["services"] = svc_map.get(hid, [])
        h["facilities"] = fac_map.get(hid, [])
        h["facility_names"] = [f["facility_name"] for f in h["facilities"]]
        h["has_emergency"] = any(s.lower() == "emergency" for s in h["services"])
        h["has_hospital_reported"] = any(
            f["source_type"] == "Hospital-reported" for f in h["facilities"]
        )
    return hospitals


def fetch_public_hospitals(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all non-rejected, non-pending hospitals visible to public users."""
    rows = conn.execute(
        """
        SELECT *
        FROM hospitals
        WHERE verification_status IN ('Verified', 'Needs verification')
        ORDER BY CASE WHEN verification_status = 'Verified' THEN 0 ELSE 1 END, name ASC
        """
    ).fetchall()
    return _attach_relations(conn, [dict(r) for r in rows])


def get_hospital_by_id(
    conn: sqlite3.Connection, hospital_id: int, include_pending: bool = False
) -> Optional[dict[str, Any]]:
    if include_pending:
        row = conn.execute(
            "SELECT * FROM hospitals WHERE hospital_id = ?", (hospital_id,)
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT * FROM hospitals
            WHERE hospital_id = ? AND verification_status IN ('Verified', 'Needs verification')
            """,
            (hospital_id,),
        ).fetchone()
    if not row:
        return None
    enriched = _attach_relations(conn, [dict(row)])[0]
    updates = conn.execute(
        """
        SELECT ru.*, u.name AS updated_by_name
        FROM resource_updates ru
        LEFT JOIN users u ON u.user_id = ru.updated_by
        WHERE ru.hospital_id = ? AND ru.review_status = 'Approved'
        ORDER BY ru.updated_at DESC, ru.update_id DESC
        LIMIT 10
        """,
        (hospital_id,),
    ).fetchall()
    enriched["recent_updates"] = [dict(u) for u in updates]
    return enriched


def get_hospitals_by_ids(
    conn: sqlite3.Connection, hospital_ids: list[int]
) -> list[dict[str, Any]]:
    if not hospital_ids:
        return []
    placeholders = ",".join("?" for _ in hospital_ids)
    rows = conn.execute(
        f"""
        SELECT * FROM hospitals
        WHERE hospital_id IN ({placeholders})
          AND verification_status IN ('Verified', 'Needs verification')
        """,
        hospital_ids,
    ).fetchall()
    by_id = {r["hospital_id"]: dict(r) for r in rows}
    ordered = [by_id[i] for i in hospital_ids if i in by_id]
    return _attach_relations(conn, ordered)


def update_hospital_facility_status(
    conn: sqlite3.Connection,
    *,
    hospital_id: int,
    facility_name: str,
    status: str,
    notes: str,
    actor_user_id: int,
) -> dict[str, Any]:
    """Update a hospital-reported facility status with timestamp + audit trail."""
    clean_name = facility_name.strip()
    clean_status = status.strip()
    if clean_status not in ALLOWED_RESOURCE_STATUSES:
        raise ValueError(f"Invalid status '{clean_status}'.")
    if not clean_name:
        raise ValueError("Facility name is required.")

    conn.execute("INSERT OR IGNORE INTO facilities (facility_name) VALUES (?)", (clean_name,))
    fac_row = conn.execute(
        "SELECT facility_id FROM facilities WHERE LOWER(facility_name) = LOWER(?)",
        (clean_name,),
    ).fetchone()
    facility_id = int(fac_row["facility_id"])

    existing = conn.execute(
        "SELECT status FROM hospital_facilities WHERE hospital_id = ? AND facility_id = ?",
        (hospital_id, facility_id),
    ).fetchone()
    prev_status = existing["status"] if existing else None
    now = utc_now_iso()
    clean_notes = notes.strip()[:300] if notes else None

    conn.execute(
        """
        INSERT INTO hospital_facilities
            (hospital_id, facility_id, status, source_type, notes, last_updated)
        VALUES (?, ?, ?, 'Hospital-reported', ?, ?)
        ON CONFLICT(hospital_id, facility_id) DO UPDATE SET
            status = excluded.status,
            source_type = 'Hospital-reported',
            notes = excluded.notes,
            last_updated = excluded.last_updated
        """,
        (hospital_id, facility_id, clean_status, clean_notes, now),
    )
    conn.execute(
        "UPDATE hospitals SET last_updated = ? WHERE hospital_id = ?",
        (now, hospital_id),
    )
    conn.execute(
        """
        INSERT INTO resource_updates
            (hospital_id, resource_type, previous_status, status, notes, review_status, updated_by, updated_at)
        VALUES (?, ?, ?, ?, ?, 'Approved', ?, ?)
        """,
        (hospital_id, clean_name, prev_status, clean_status, clean_notes, actor_user_id, now),
    )
    log_audit(
        conn,
        actor_user_id,
        "RESOURCE_STATUS_UPDATED",
        "hospital_facility",
        f"{hospital_id}:{facility_id}",
        f"{clean_name}: {prev_status or 'None'} -> {clean_status}",
    )
    conn.commit()
    return {"facility_name": clean_name, "status": clean_status, "last_updated": now}


def sync_hospital_services_and_facilities(
    conn: sqlite3.Connection,
    *,
    hospital_id: int,
    service_ids: list[int],
    facility_ids: list[int],
    actor_user_id: int,
) -> None:
    """Update the set of services and facilities offered by a hospital."""
    now = utc_now_iso()
    conn.execute("DELETE FROM hospital_services WHERE hospital_id = ?", (hospital_id,))
    for sid in set(service_ids):
        conn.execute(
            "INSERT OR IGNORE INTO hospital_services (hospital_id, service_id) VALUES (?, ?)",
            (hospital_id, sid),
        )

    existing_facs = {
        r["facility_id"]
        for r in conn.execute(
            "SELECT facility_id FROM hospital_facilities WHERE hospital_id = ?", (hospital_id,)
        ).fetchall()
    }
    target_facs = set(facility_ids)
    for fid in existing_facs - target_facs:
        conn.execute(
            "DELETE FROM hospital_facilities WHERE hospital_id = ? AND facility_id = ?",
            (hospital_id, fid),
        )
    for fid in target_facs - existing_facs:
        conn.execute(
            """
            INSERT INTO hospital_facilities
                (hospital_id, facility_id, status, source_type, last_updated)
            VALUES (?, ?, 'Available', 'Hospital-reported', ?)
            """,
            (hospital_id, fid, now),
        )
    conn.execute("UPDATE hospitals SET last_updated = ? WHERE hospital_id = ?", (now, hospital_id))
    log_audit(
        conn,
        actor_user_id,
        "SERVICES_FACILITIES_UPDATED",
        "hospital",
        hospital_id,
        f"Services={len(set(service_ids))}, Facilities={len(target_facs)}",
    )
    conn.commit()


def update_hospital_profile(
    conn: sqlite3.Connection,
    *,
    hospital_id: int,
    address: str,
    area: str,
    pincode: str,
    phone: str,
    email: str,
    website: str,
    description: str,
    ownership_type: str,
    actor_user_id: int,
) -> None:
    """Update approved hospital profile fields and log change for audit/review."""
    current = conn.execute(
        "SELECT * FROM hospitals WHERE hospital_id = ?", (hospital_id,)
    ).fetchone()
    if not current:
        raise ValueError("Hospital not found.")

    clean_area = area.strip() or current["area"]
    clean_address = address.strip() or None
    clean_pincode = pincode.strip() or None
    clean_phone = phone.strip() or None
    clean_email = email.strip() or None
    clean_website = website.strip() or None
    clean_desc = description.strip()[:1000] if description else None
    clean_ownership = (
        ownership_type.strip()
        if ownership_type.strip() in ALLOWED_OWNERSHIP_TYPES
        else current["ownership_type"]
    )
    now = utc_now_iso()

    # Check if address or area changed (sensitive change -> create admin review note)
    sensitive_changed = (clean_address != current["address"]) or (clean_area != current["area"])

    conn.execute(
        """
        UPDATE hospitals
        SET address = ?, area = ?, pincode = ?, phone = ?, email = ?,
            website = ?, description = ?, ownership_type = ?, last_updated = ?
        WHERE hospital_id = ?
        """,
        (
            clean_address,
            clean_area,
            clean_pincode,
            clean_phone,
            clean_email,
            clean_website,
            clean_desc,
            clean_ownership,
            now,
            hospital_id,
        ),
    )

    if sensitive_changed:
        conn.execute(
            """
            INSERT INTO hospital_requests
                (hospital_id, hospital_name, submitted_by, request_type, payload_json, status, created_at)
            VALUES (?, ?, ?, 'Address / Location Change Review', ?, 'Pending', ?)
            """,
            (
                hospital_id,
                current["name"],
                actor_user_id,
                json.dumps({"address": clean_address, "area": clean_area, "phone": clean_phone}),
                now,
            ),
        )

    log_audit(
        conn,
        actor_user_id,
        "HOSPITAL_PROFILE_UPDATED",
        "hospital",
        hospital_id,
        f"Updated profile fields (sensitive_review={sensitive_changed})",
    )
    conn.commit()


def get_admin_dashboard_data(conn: sqlite3.Connection) -> dict[str, Any]:
    """Aggregate metrics, hospitals, pending requests, updates, and audit logs for Admin Portal."""
    total_hospitals = conn.execute("SELECT COUNT(*) AS c FROM hospitals").fetchone()["c"]
    pending_verification = conn.execute(
        "SELECT COUNT(*) AS c FROM hospitals WHERE verification_status IN ('Needs verification', 'Pending')"
    ).fetchone()["c"]
    total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    total_searches = conn.execute("SELECT COUNT(*) AS c FROM search_logs").fetchone()["c"]

    all_hospitals = _attach_relations(
        conn,
        [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM hospitals
                ORDER BY
                    CASE verification_status
                        WHEN 'Pending' THEN 0
                        WHEN 'Needs verification' THEN 1
                        WHEN 'Verified' THEN 2
                        ELSE 3
                    END,
                    name ASC
                """
            ).fetchall()
        ],
    )

    requests = [
        dict(r)
        for r in conn.execute(
            """
            SELECT hr.*, u.name AS submitter_name, u.email AS submitter_email
            FROM hospital_requests hr
            LEFT JOIN users u ON u.user_id = hr.submitted_by
            ORDER BY CASE WHEN hr.status = 'Pending' THEN 0 ELSE 1 END, hr.created_at DESC, hr.request_id DESC
            LIMIT 30
            """
        ).fetchall()
    ]
    for req in requests:
        try:
            req["payload"] = json.loads(req["payload_json"])
        except (TypeError, json.JSONDecodeError):
            req["payload"] = {}

    recent_updates = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ru.*, h.name AS hospital_name, u.name AS staff_name
            FROM resource_updates ru
            JOIN hospitals h ON h.hospital_id = ru.hospital_id
            LEFT JOIN users u ON u.user_id = ru.updated_by
            ORDER BY ru.updated_at DESC
            LIMIT 20
            """
        ).fetchall()
    ]

    return {
        "metrics": {
            "total_hospitals": total_hospitals,
            "pending_verification": pending_verification,
            "total_users": total_users,
            "total_searches": total_searches,
        },
        "hospitals": all_hospitals,
        "requests": requests,
        "recent_updates": recent_updates,
    }
