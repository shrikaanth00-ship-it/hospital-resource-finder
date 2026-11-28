"""Environment-driven configuration for Hospital Resource Finder."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv_if_present() -> None:
    """Lightweight .env loader so no external dotenv dependency is required."""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv_if_present()


class Config:
    """Default application configuration."""

    BASE_DIR = BASE_DIR
    SECRET_KEY = os.environ.get(
        "SECRET_KEY", "dev-hrf-bengaluru-change-in-production-9f8e7d6c"
    )
    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH", str(BASE_DIR / "database" / "hospital.db")
    )
    EXCEL_DATA_PATH = os.environ.get(
        "EXCEL_DATA_PATH", str(BASE_DIR / "data" / "bengaluru_hospital_database.xlsx")
    )
    MAP_TILE_URL = os.environ.get(
        "MAP_TILE_URL", "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
    )
    MAP_ATTRIBUTION = os.environ.get(
        "MAP_ATTRIBUTION", "&copy; OpenStreetMap contributors"
    )
    GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    DEFAULT_CITY = "Bengaluru"
    DEFAULT_CENTER_LAT = 12.9716
    DEFAULT_CENTER_LNG = 77.5946
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
