-- Hospital Resource Finder — Relational Schema (SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS hospitals (
    hospital_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT,
    area TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    pincode TEXT,
    phone TEXT,
    email TEXT,
    website TEXT,
    description TEXT,
    latitude REAL,
    longitude REAL,
    ownership_type TEXT DEFAULT 'Needs verification',
    verification_status TEXT NOT NULL DEFAULT 'Needs verification'
        CHECK (verification_status IN ('Verified', 'Needs verification', 'Pending', 'Rejected')),
    source_info TEXT DEFAULT 'Starter Excel Registry',
    source_notes TEXT,
    last_verified TEXT,
    last_updated TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(name, area)
);

CREATE TABLE IF NOT EXISTS services (
    service_id INTEGER PRIMARY KEY AUTOINCREMENT,
    service_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS hospital_services (
    hospital_id INTEGER NOT NULL,
    service_id INTEGER NOT NULL,
    PRIMARY KEY (hospital_id, service_id),
    FOREIGN KEY (hospital_id) REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    FOREIGN KEY (service_id) REFERENCES services(service_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS facilities (
    facility_id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS hospital_facilities (
    hospital_id INTEGER NOT NULL,
    facility_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Needs verification'
        CHECK (status IN ('Available', 'Limited', 'Unavailable', 'Listed', 'Needs verification')),
    source_type TEXT NOT NULL DEFAULT 'Directory'
        CHECK (source_type IN ('Directory', 'Hospital-reported', 'Verified', 'Needs verification')),
    notes TEXT,
    last_updated TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (hospital_id, facility_id),
    FOREIGN KEY (hospital_id) REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    FOREIGN KEY (facility_id) REFERENCES facilities(facility_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'hospital_staff', 'public')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS hospital_users (
    user_id INTEGER NOT NULL,
    hospital_id INTEGER NOT NULL,
    approval_status TEXT NOT NULL DEFAULT 'Approved'
        CHECK (approval_status IN ('Approved', 'Pending', 'Rejected')),
    PRIMARY KEY (user_id, hospital_id),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(hospital_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS resource_updates (
    update_id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id INTEGER NOT NULL,
    resource_type TEXT NOT NULL,
    previous_status TEXT,
    status TEXT NOT NULL,
    notes TEXT,
    review_status TEXT NOT NULL DEFAULT 'Approved'
        CHECK (review_status IN ('Approved', 'Pending', 'Rejected')),
    updated_by INTEGER,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    FOREIGN KEY (hospital_id) REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    FOREIGN KEY (updated_by) REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS hospital_requests (
    request_id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id INTEGER,
    hospital_name TEXT NOT NULL,
    submitted_by INTEGER,
    request_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Approved', 'Rejected')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    reviewed_by INTEGER,
    reviewed_at TEXT,
    FOREIGN KEY (hospital_id) REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    FOREIGN KEY (submitted_by) REFERENCES users(user_id) ON DELETE SET NULL,
    FOREIGN KEY (reviewed_by) REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    details TEXT,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    FOREIGN KEY (actor_id) REFERENCES users(user_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS search_logs (
    search_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT,
    area TEXT,
    service TEXT,
    facility TEXT,
    emergency_mode INTEGER NOT NULL DEFAULT 0,
    results_count INTEGER NOT NULL DEFAULT 0,
    searched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_hospitals_area ON hospitals(area);
CREATE INDEX IF NOT EXISTS idx_hospitals_verification ON hospitals(verification_status);
CREATE INDEX IF NOT EXISTS idx_hospital_services_service ON hospital_services(service_id);
CREATE INDEX IF NOT EXISTS idx_hospital_facilities_facility ON hospital_facilities(facility_id);
CREATE INDEX IF NOT EXISTS idx_resource_updates_hospital ON resource_updates(hospital_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_timestamp ON audit_log(timestamp DESC);
