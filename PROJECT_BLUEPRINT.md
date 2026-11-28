# Hospital Resource Finder — Project Blueprint & Technical Specification

> *"Find the right healthcare resource, in the right place, with reliable and up-to-date information."*

This document serves as the repository's master architectural reference, derived directly from `Hospital_Resource_Finder_Antigravity_Build_Blueprint.pdf`.

---

## 1. Project Vision & Core Principles

**Hospital Resource Finder** is a two-sided healthcare discovery platform for **Bengaluru**, supported by an **Admin Moderation Portal**:
1. **User Portal**: Public patients and family members search hospitals by name, area/locality, medical service, facility, and optional distance radius (2 km, 5 km, 10 km, 20 km), compare hospitals side-by-side, view interactive Leaflet + OpenStreetMap markers, open turn-by-turn directions, and use a dedicated Emergency Search flow.
2. **Hospital Portal**: Authenticated hospital staff manage only their own hospital's profile, medical services, facilities, and timestamped hospital-reported resource statuses (`Available`, `Limited`, `Unavailable`).
3. **Admin Portal**: Administrators verify hospital records, moderate registration/profile/facility requests, manage master services/facilities, inspect system metrics, and audit all sensitive changes.

### Healthcare Data Integrity & Safety Rules
- **Strict Separation of Truth**: Directory data, `Hospital-reported` statuses, and live clinical capacity are clearly distinguished in the UI.
- **No Fabricated Claims**: The platform never claims live bed, ICU, or doctor availability unless connected to a verified real-time clinical feed. Unknown values remain blank or explicitly labeled `Needs verification`.
- **Timestamps Everywhere**: Every hospital-reported facility/resource status displays its `Last updated` timestamp.
- **Emergency Safety Notice**: Emergency Search prioritizes hospitals listed with Emergency services and displays a prominent medical disclaimer instructing users to call `108` / `112` or contact the hospital directly to confirm capacity.

---

## 2. Folder Structure

```text
.
├── app.py                              # Flask application factory, error handlers, health check
├── config.py                           # Environment-driven configuration (zero hardcoded secrets)
├── requirements.txt                    # Python dependencies
├── PROJECT_BLUEPRINT.md                # Master architecture & API specification
├── data/
│   └── bengaluru_hospital_database.xlsx # Starter Bengaluru hospital dataset (replaceable)
├── database/
│   ├── schema.sql                      # Core relational schema (SQLite)
│   ├── db.py                           # Connection lifecycle & schema initialization
│   ├── seed_excel.py                   # Excel generator + pandas validation/dedup importer
│   └── hospital.db                     # Generated SQLite database
├── models/
│   ├── hospital_model.py               # Hospital, service, facility, update & request queries
│   └── user_model.py                   # User, hospital_users & audit_log queries
├── services/
│   ├── search_service.py               # Validation, filtering, Haversine distance & relevance sort
│   └── map_service.py                  # Coordinate filtering, marker serialization & directions URLs
├── routes/
│   ├── auth_routes.py                  # Login, logout, hospital registration, RBAC & CSRF guards
│   ├── user_routes.py                  # Home, Search+Map, Details, Compare, Emergency & JSON APIs
│   ├── hospital_routes.py              # Isolated Hospital Dashboard, resource/service/profile updates
│   └── admin_routes.py                 # Admin Dashboard, verification queue, request review & reports
├── templates/
│   ├── base.html                       # Shared responsive layout, navigation & flash alerts
│   ├── auth/                           # Staff/Admin login & hospital registration views
│   ├── user/                           # Home, Search+Map, Hospital Details, Compare, Emergency, About
│   ├── hospital/                       # Hospital Staff Dashboard & management controls
│   ├── admin/                          # Admin Panel, verification queue, catalog & audit log
│   └── errors/                         # Accessible error state templates
├── static/
│   ├── css/styles.css                  # Healthcare design system (white, soft blue, dark navy)
│   ├── js/main.js                      # Search state persistence, compare tray, tabs & UI helpers
│   ├── js/map.js                       # Leaflet + OpenStreetMap markers, popups & geolocation
│   └── images/                         # SVG branding & healthcare illustrations
└── tests/
    └── test_app.py                     # Automated pytest suite covering all acceptance criteria
```

---

## 3. Database Schema

| Table | Key Columns | Purpose |
| :--- | :--- | :--- |
| `hospitals` | `hospital_id`, `name`, `address`, `area`, `city`, `pincode`, `phone`, `email`, `website`, `description`, `latitude`, `longitude`, `ownership_type`, `verification_status`, `source_info`, `source_notes`, `last_verified`, `last_updated` | Core Bengaluru hospital directory records |
| `services` | `service_id`, `service_name` | Normalized catalog of medical specialties |
| `hospital_services` | `hospital_id`, `service_id` | Many-to-many hospital-to-service mapping |
| `facilities` | `facility_id`, `facility_name` | Normalized catalog of clinical/support facilities |
| `hospital_facilities` | `hospital_id`, `facility_id`, `status`, `source_type`, `notes`, `last_updated` | Facility presence + hospital-reported status & timestamp |
| `users` | `user_id`, `name`, `email`, `password_hash`, `role` | Authenticated Hospital Staff & Admin accounts |
| `hospital_users` | `user_id`, `hospital_id`, `approval_status` | Enforces 1-to-1 / staff-to-hospital ownership isolation |
| `resource_updates` | `update_id`, `hospital_id`, `resource_type`, `previous_status`, `status`, `notes`, `review_status`, `updated_by`, `updated_at` | Chronological log of hospital-reported resource updates |
| `hospital_requests` | `request_id`, `hospital_id`, `submitted_by`, `request_type`, `payload_json`, `status`, `created_at`, `reviewed_by`, `reviewed_at` | Admin moderation queue for registrations & sensitive edits |
| `audit_log` | `log_id`, `actor_id`, `action`, `entity_type`, `entity_id`, `details`, `timestamp` | Immutable audit trail of security & data events |
| `search_logs` | `search_id`, `query`, `area`, `service`, `facility`, `emergency_mode`, `results_count`, `searched_at` | Anonymized search metrics for Admin analytics |

---

## 4. Routes & API Contracts

### Public User Portal & REST APIs
- `GET /health` — Service & database health check (`200 OK` JSON).
- `GET /` — Screen 1: User Home Page.
- `GET /search` — Screen 2: Search Results + Interactive Map (`q`, `area`, `service`, `facility`, `radius`, `lat`, `lng`, `sort`, `view`).
- `GET /hospitals/<hospital_id>` — Screen 3: Hospital Details Page.
- `GET /compare` — Side-by-side comparison (`ids=1,2,3`).
- `GET /emergency` — Screen 6: Emergency Search + safety disclaimer.
- `GET /about` — Data transparency & methodology page.
- `GET /api/hospitals` — JSON search endpoint returning `hospitals`, `markers`, `filters`, and `count`.
- `GET /api/hospitals/<hospital_id>` — JSON detail endpoint for a single hospital.
- `GET /api/meta` — JSON list of areas, services, and facilities.

### Authentication
- `GET|POST /auth/login` — Staff and Admin session login with hashed password check.
- `GET|POST /auth/register-hospital` — Submit new hospital / staff registration into Admin verification queue.
- `POST /auth/logout` — Session termination.

### Hospital Portal (`role = hospital_staff`, isolated to own `hospital_id`)
- `GET /hospital/dashboard` — Screen 4: Hospital Dashboard.
- `POST /hospital/resources/update` — Update facility/resource status (`Available`, `Limited`, `Unavailable`, `Needs verification`) with timestamp + audit log.
- `POST /hospital/services/update` — Add or remove medical services & facilities for own hospital.
- `POST /hospital/profile/update` — Update hospital contact/profile details (sensitive changes logged for Admin review).

### Admin Portal (`role = admin`)
- `GET /admin/dashboard` — Screen 5: Admin Panel (metrics, verification queue, hospital requests, catalog controls, audit trail).
- `POST /admin/hospitals/<hospital_id>/verify` — Verify or flag hospital record.
- `POST /admin/requests/<request_id>/review` — Approve or reject pending hospital request.
- `POST /admin/hospitals/add` — Add new hospital record with duplicate check.
- `POST /admin/catalog/service` & `POST /admin/catalog/facility` — Add master services/facilities.
- `GET /admin/report` — Download CSV summary report of hospitals and verification status.
