# Hospital Resource Finder

> *"Find the right healthcare resource, in the right place, with reliable and up-to-date information."*

**Hospital Resource Finder** is a two-sided healthcare discovery web platform for **Bengaluru**, built with **Python (Flask)**, **SQLite**, **HTML5/CSS3/JavaScript**, and **Leaflet + OpenStreetMap**.

- **User Portal**: Search hospitals by keyword, Bengaluru locality, medical specialty, facility, and Haversine distance radius (`2 km`–`20 km`), inspect verified vs. hospital-reported statuses, compare up to 4 hospitals side-by-side, view interactive map pins and Google Maps directions, and access a dedicated **Emergency Search** mode.
- **Hospital Staff Portal**: Authenticated, per-hospital isolated dashboard allowing authorized staff to update profile details, manage specialties/facilities, and publish timestamped `Hospital-reported` resource statuses (`Available`, `Limited`, `Unavailable`).
- **Admin Moderation Console**: Verify directory records, approve or reject hospital onboarding and profile-change requests, manage master service/facility catalogs, inspect immutable audit logs, and export CSV reports.

---

## Healthcare Data Integrity & Clinical Disclaimer

- **Three Distinct Information Tiers**: Baseline directory listings, timestamped `Hospital-reported` statuses, and `Needs verification` entries are clearly labeled throughout the UI.
- **No Fabricated Capacity Claims**: Unknown phone numbers, coordinates, or facility statuses remain blank or labeled `Needs verification`. The platform does **not** claim live clinical bed or ICU guarantees unless connected to a verified live hospital feed.
- **Emergency Guidance**: In a medical emergency, dial **108** or **112** immediately and confirm capacity directly with the hospital emergency desk.

---

## Project Structure

```text
.
├── app.py                              # Flask application factory, CSRF protection & error handlers
├── config.py                           # Environment-variable configuration
├── requirements.txt                    # Python dependencies
├── PROJECT_BLUEPRINT.md                # Architecture, database schema & API contracts
├── data/
│   └── bengaluru_hospital_database.xlsx # Starter Bengaluru hospital dataset (replaceable)
├── database/
│   ├── schema.sql                      # Relational SQLite schema
│   ├── db.py                           # Connection management & schema initializer
│   └── seed_excel.py                   # Pandas Excel validation, deduplication & seed pipeline
├── models/
│   ├── hospital_model.py               # Hospital, service, facility & moderation queries
│   └── user_model.py                   # Authentication, staff isolation & audit logging
├── routes/
│   ├── user_routes.py                  # Public User Portal views & JSON APIs
│   ├── auth_routes.py                  # Session login, logout, registration & RBAC guards
│   ├── hospital_routes.py              # Isolated Hospital Staff Portal routes
│   └── admin_routes.py                 # Admin verification, request review & CSV reports
├── services/
│   ├── search_service.py               # Input validation, Haversine distance & relevance sort
│   └── map_service.py                  # Map marker serialization & directions URL builder
├── static/                             # Responsive healthcare CSS, JS & SVG illustrations
├── templates/                          # Jinja2 templates for User, Hospital & Admin portals
└── tests/
    └── test_app.py                     # Automated pytest acceptance suite
```

---

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment (Optional)

Copy `.env.example` to `.env` and set a custom `SECRET_KEY` for deployment:

```bash
cp .env.example .env
```

### 3. Run the Application

```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser. On first launch, the app automatically initializes `database/hospital.db` from `data/bengaluru_hospital_database.xlsx`.

### 4. Run Automated Acceptance Tests

```bash
pytest -v
```

---

## Demo Accounts (Local Evaluation)

| Role | Email | Default Password (configurable via env) | Scope |
| :--- | :--- | :--- | :--- |
| **Hospital A Staff** | `staff.manipal@hrf-bengaluru.org` | `Hospital@HRF2026` | Manipal Hospital (Old Airport Road) |
| **Hospital B Staff** | `staff.fortis@hrf-bengaluru.org` | `Hospital@HRF2026` | Fortis Hospital (Bannerghatta Road) |
| **Administrator** | `admin@hrf-bengaluru.org` | `Admin@HRF2026` | Full verification & moderation console |
