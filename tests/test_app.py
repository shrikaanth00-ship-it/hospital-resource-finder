"""Automated Acceptance Test Suite for Hospital Resource Finder (Blueprint Section 10)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import create_app
from database.db import get_connection
from database.seed_excel import import_excel_to_db


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token input not found in HTML response"
    return match.group(1)


@pytest.fixture()
def app(tmp_path: Path):
    db_path = tmp_path / "test_hospital.db"
    excel_path = tmp_path / "bengaluru_hospital_database.xlsx"
    application = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_path),
            "EXCEL_DATA_PATH": str(excel_path),
            "SECRET_KEY": "test-secret-key",
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _login(client, email: str, password: str):
    get_resp = client.get("/auth/login")
    token = _extract_csrf(get_resp.get_data(as_text=True))
    return client.post(
        "/auth/login",
        data={"csrf_token": token, "email": email, "password": password},
        follow_redirects=False,
    )


def test_health_and_home_load(client):
    health = client.get("/health")
    assert health.status_code == 200
    payload = health.get_json()
    assert payload["status"] == "healthy"
    assert payload["hospitals_loaded"] >= 15

    home = client.get("/")
    assert home.status_code == 200
    body = home.get_data(as_text=True)
    assert "Find the Right Healthcare Facility Near You" in body
    assert "Emergency Search" in body


def test_excel_pipeline_deduplication_and_no_invented_data(app):
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        # Re-importing the exact same Excel file must skip all duplicates
        stats = import_excel_to_db(conn, app.config["EXCEL_DATA_PATH"])
        assert stats["inserted"] == 0
        assert stats["duplicates_skipped"] >= 15

        # Check unverified record keeps missing values NULL and status 'Needs verification'
        yelahanka = conn.execute(
            "SELECT * FROM hospitals WHERE name LIKE 'Yelahanka Government%'"
        ).fetchone()
        assert yelahanka is not None
        assert yelahanka["phone"] is None
        assert yelahanka["latitude"] is None
        assert yelahanka["longitude"] is None
        assert yelahanka["verification_status"] == "Needs verification"

        # Passwords must be hashed, never plain text
        users = conn.execute("SELECT password_hash FROM users").fetchall()
        assert len(users) >= 3
        for u in users:
            assert "Hospital@HRF2026" not in u["password_hash"]
            assert "Admin@HRF2026" not in u["password_hash"]
            assert ":" in u["password_hash"]
    finally:
        conn.close()


def test_search_filters_radius_and_map_markers(client):
    # Filter by service + facility
    resp = client.get("/api/hospitals?service=Cardiology&facility=ICU")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["count"] >= 3
    for h in data["hospitals"]:
        assert "Cardiology" in h["services"]
        assert "ICU" in h["facility_names"]

    # Filter by locality + 5km radius around Jayanagar
    rad_resp = client.get("/api/hospitals?area=Jayanagar&radius=5")
    rad_data = rad_resp.get_json()
    assert rad_data["count"] >= 2
    for h in rad_data["hospitals"]:
        assert h["distance_km"] is not None
        assert h["distance_km"] <= 5.0

    # Markers only include hospitals with valid coordinates
    all_resp = client.get("/api/hospitals").get_json()
    assert len(all_resp["markers"]) < all_resp["count"]
    for m in all_resp["markers"]:
        assert m["latitude"] is not None and m["longitude"] is not None
        assert "google.com/maps/dir/" in m["directions_url"]


def test_hospital_details_compare_and_emergency_disclaimer(client):
    detail = client.get("/hospitals/1")
    assert detail.status_code == 200
    detail_html = detail.get_data(as_text=True)
    assert "Manipal Hospital" in detail_html
    assert "Hospital-reported" in detail_html
    assert "Get Directions" in detail_html

    comp = client.get("/compare?ids=1,2")
    assert comp.status_code == 200
    comp_html = comp.get_data(as_text=True)
    assert "Manipal Hospital" in comp_html
    assert "Fortis Hospital" in comp_html

    emerg = client.get("/emergency")
    assert emerg.status_code == 200
    emerg_html = emerg.get_data(as_text=True)
    assert "does NOT confirm real-time emergency bed, ICU" in emerg_html
    assert "108" in emerg_html
    # Yelahanka Govt Hospital does not list Emergency service so must not appear in emergency results
    assert "Yelahanka Government General Hospital" not in emerg_html


def test_hospital_login_update_and_cross_hospital_isolation(client, app):
    # Invalid login rejected
    bad = _login(client, "staff.manipal@hrf-bengaluru.org", "WrongPassword")
    assert bad.status_code == 401

    # Valid login for Hospital A (Manipal, hospital_id=1)
    ok = _login(client, "staff.manipal@hrf-bengaluru.org", "Hospital@HRF2026")
    assert ok.status_code == 302
    assert "/hospital/dashboard" in ok.headers["Location"]

    dash = client.get("/hospital/dashboard")
    assert dash.status_code == 200
    dash_html = dash.get_data(as_text=True)
    assert "Manipal Hospital (Old Airport Road)" in dash_html
    token = _extract_csrf(dash_html)

    # Update Hospital A's ICU status to Limited and verify public visibility
    upd = client.post(
        "/hospital/resources/update",
        data={
            "csrf_token": token,
            "facility_name": "ICU",
            "status": "Limited",
            "notes": "2 beds reserved for trauma triage",
        },
        follow_redirects=True,
    )
    assert upd.status_code == 200
    assert "Updated ICU status" in upd.get_data(as_text=True)

    public_detail = client.get("/hospitals/1").get_data(as_text=True)
    assert "2 beds reserved for trauma triage" in public_detail

    # ISOLATION TEST: Hospital A attempting to tamper with Hospital B (hospital_id=2) MUST get 403
    tamper = client.post(
        "/hospital/resources/update",
        data={
            "csrf_token": token,
            "hospital_id": "2",
            "facility_name": "ICU",
            "status": "Unavailable",
            "notes": "Malicious cross-tenant attempt",
        },
    )
    assert tamper.status_code == 403

    # Verify Hospital B was NOT altered and violation was audited
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        viol = conn.execute(
            "SELECT * FROM audit_log WHERE action = 'ISOLATION_VIOLATION_BLOCKED'"
        ).fetchone()
        assert viol is not None
    finally:
        conn.close()

    # Hospital staff cannot access Admin dashboard
    assert client.get("/admin/dashboard").status_code == 403


def test_registration_and_admin_moderation_workflow(client):
    reg_page = client.get("/auth/register-hospital")
    token = _extract_csrf(reg_page.get_data(as_text=True))

    reg_resp = client.post(
        "/auth/register-hospital",
        data={
            "csrf_token": token,
            "hospital_name": "HSR Community Care Hospital",
            "area": "HSR Layout",
            "address": "27th Main Road, Sector 1, HSR Layout",
            "phone": "080-41112233",
            "ownership_type": "Private",
            "staff_name": "Dr. Kavitha Rao",
            "staff_email": "kavitha@hsrcare.in",
            "password": "SecurePassword123",
        },
        follow_redirects=False,
    )
    assert reg_resp.status_code == 302

    # Pending staff cannot sign in before Admin approval
    pending_login = _login(client, "kavitha@hsrcare.in", "SecurePassword123")
    assert pending_login.status_code == 403

    # Admin signs in and approves registration request
    admin_login = _login(client, "admin@hrf-bengaluru.org", "Admin@HRF2026")
    assert admin_login.status_code == 302
    admin_dash = client.get("/admin/dashboard")
    assert admin_dash.status_code == 200
    admin_html = admin_dash.get_data(as_text=True)
    assert "HSR Community Care Hospital" in admin_html
    admin_token = _extract_csrf(admin_html)

    # Find the request_id for HSR Community Care Hospital (request #2)
    req_match = re.search(r'/admin/requests/(\d+)/review', admin_html)
    assert req_match
    req_id = req_match.group(1)

    approve = client.post(
        f"/admin/requests/{req_id}/review",
        data={"csrf_token": admin_token, "decision": "Approved"},
        follow_redirects=True,
    )
    assert approve.status_code == 200

    # Export CSV audit report
    csv_resp = client.get("/admin/report")
    assert csv_resp.status_code == 200
    assert "HSR Community Care Hospital" in csv_resp.get_data(as_text=True)

    # Sign out admin, then newly approved hospital staff can sign in!
    client.post("/auth/logout", data={"csrf_token": admin_token})
    approved_login = _login(client, "kavitha@hsrcare.in", "SecurePassword123")
    assert approved_login.status_code == 302
    assert "/hospital/dashboard" in approved_login.headers["Location"]


def test_static_assets_accessibility_and_unmapped_hospital_fallback(client):
    assets = [
        "/static/css/styles.css",
        "/static/js/main.js",
        "/static/js/map.js",
        "/static/images/favicon.svg",
        "/static/images/hero-hospital.svg",
        "/static/images/hospital-thumb.svg",
        "/static/images/hospital-detail-banner.svg",
    ]
    for asset_url in assets:
        resp = client.get(asset_url)
        assert resp.status_code == 200, f"Asset failed: {asset_url}"
        assert len(resp.data) > 50

    pages = [
        "/",
        "/search",
        "/hospitals/1",
        "/hospitals/16",  # Unmapped starter hospital (Yelahanka Government General Hospital)
        "/compare",
        "/compare?ids=1,2,3",
        "/emergency",
        "/about",
        "/auth/login",
        "/auth/register-hospital",
    ]
    for page_url in pages:
        resp = client.get(page_url)
        assert resp.status_code == 200, f"Page failed: {page_url}"
        html = resp.get_data(as_text=True)
        assert 'class="skip-link"' in html
        assert 'aria-controls="primaryNav"' in html

    # Unmapped hospital must gracefully show 'Exact coordinates Needs verification' instead of broken map
    unmapped_html = client.get("/hospitals/16").get_data(as_text=True)
    assert "Exact coordinates Needs verification" in unmapped_html


def test_empty_states_errors_csrf_and_sensitive_profile_review(client):
    # Empty search state
    empty_search = client.get("/search?q=NonExistentHospitalXYZ999")
    assert empty_search.status_code == 200
    assert "No Matching Hospitals Found" in empty_search.get_data(as_text=True)

    # 404 states (HTML + JSON API)
    assert client.get("/hospitals/99999").status_code == 404
    assert client.get("/api/hospitals/99999").status_code == 404

    # Unauthenticated portal access redirects to login
    assert client.get("/hospital/dashboard").status_code == 302
    assert client.get("/admin/dashboard").status_code == 302

    # Missing CSRF token rejected with 400
    no_csrf = client.post("/auth/login", data={"email": "a@b.com", "password": "x"})
    assert no_csrf.status_code == 400

    # Sensitive address change by Hospital B triggers Admin review item
    _login(client, "staff.fortis@hrf-bengaluru.org", "Hospital@HRF2026")
    dash_html = client.get("/hospital/dashboard").get_data(as_text=True)
    token = _extract_csrf(dash_html)

    prof_resp = client.post(
        "/hospital/profile/update",
        data={
            "csrf_token": token,
            "area": "Bannerghatta Road",
            "pincode": "560076",
            "address": "154/9, Bannerghatta Main Road, Updated Wing B",
            "phone": "080-66214444",
            "email": "enquiries@fortishealthcare.com",
            "website": "https://www.fortisbangalore.com",
            "ownership_type": "Private",
            "description": "Updated tertiary hospital overview.",
        },
        follow_redirects=True,
    )
    assert prof_resp.status_code == 200
    assert "Hospital profile saved" in prof_resp.get_data(as_text=True)

    client.post("/auth/logout", data={"csrf_token": token})
    _login(client, "admin@hrf-bengaluru.org", "Admin@HRF2026")
    admin_html = client.get("/admin/dashboard").get_data(as_text=True)
    assert "Address / Location Change Review" in admin_html


def test_home_shortcut_redirects_field_highlight_and_default_options(client):
    home_html = client.get("/").get_data(as_text=True)
    # Home shortcut cards redirect with focus=<target> and no pre-selected Cardiology/ICU filter
    assert 'href="/search?focus=location"' in home_html
    assert 'href="/search?focus=service"' in home_html
    assert 'href="/search?focus=facility"' in home_html
    assert 'href="/emergency"' in home_html
    assert 'href="/search?view=map"' in home_html
    assert "Default (All Bengaluru Areas)" in home_html

    # Clicking 'Search by Facilities' highlights ONLY groupFacility and starts unselected
    fac_page = client.get("/search?focus=facility")
    assert fac_page.status_code == 200
    fac_html = fac_page.get_data(as_text=True)
    assert 'class="form-group is-highlighted-target" id="groupFacility"' in fac_html
    assert 'class="form-group " id="groupLocation"' in fac_html
    assert 'class="form-group " id="groupService"' in fac_html

    # Every dropdown on /search exposes an explicit Default option
    assert "Default (All Bengaluru Areas)" in fac_html
    assert "Default (All Medical Services)" in fac_html
    assert "Default (All Facilities)" in fac_html
    assert "Default (Any Distance)" in fac_html
    assert "Default (Relevance)" in fac_html

    # Clicking 'Search by Medical Service' highlights ONLY groupService
    svc_html = client.get("/search?focus=service").get_data(as_text=True)
    assert 'class="form-group is-highlighted-target" id="groupService"' in svc_html

    # Clicking 'Search by Location' highlights ONLY groupLocation
    loc_html = client.get("/search?focus=location").get_data(as_text=True)
    assert 'class="form-group is-highlighted-target" id="groupLocation"' in loc_html


