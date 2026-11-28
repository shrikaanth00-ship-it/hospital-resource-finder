"""Hospital Resource Finder — Main Flask Application Entry Point."""

from __future__ import annotations

import os
import secrets
from datetime import datetime
from typing import Any, Optional

from flask import Flask, abort, jsonify, render_template, request, session

from config import Config
from database.db import close_db, get_connection, get_db, init_schema
from database.seed_excel import (
    ensure_starter_excel,
    import_excel_to_db,
    seed_default_accounts_and_demo_activity,
)
from routes.admin_routes import admin_bp
from routes.auth_routes import auth_bp
from routes.hospital_routes import hospital_bp
from routes.user_routes import user_bp


def bootstrap_database(app: Flask) -> None:
    """Ensure SQLite schema exists and starter Bengaluru Excel data is imported once."""
    conn = get_connection(app.config["DATABASE_PATH"])
    try:
        init_schema(conn)
        count = conn.execute("SELECT COUNT(*) AS cnt FROM hospitals").fetchone()["cnt"]
        if count == 0:
            excel_path = ensure_starter_excel(app.config["EXCEL_DATA_PATH"])
            import_excel_to_db(conn, excel_path)
        seed_default_accounts_and_demo_activity(conn)
    finally:
        conn.close()


def create_app(test_config: Optional[dict[str, Any]] = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config["CSRF_ENABLED"] = True

    if test_config:
        app.config.update(test_config)

    if app.config.get("AUTO_BOOTSTRAP_DB", True):
        bootstrap_database(app)

    app.teardown_appcontext(close_db)

    # CSRF protection for all state-mutating POST requests
    @app.before_request
    def csrf_protect() -> None:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(24)
        if request.method == "POST" and app.config.get("CSRF_ENABLED", True):
            token = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
            if not token or not secrets.compare_digest(str(token), str(session["csrf_token"])):
                abort(400, description="Invalid or missing CSRF security token. Please refresh and try again.")

    # Template formatting helpers
    @app.template_filter("pretty_ts")
    def pretty_timestamp(value: Optional[str]) -> str:
        if not value:
            return "Needs verification"
        try:
            clean = value.replace("Z", "+00:00")
            dt = datetime.fromisoformat(clean)
            return dt.strftime("%d %b %Y, %I:%M %p UTC")
        except ValueError:
            return str(value)

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        return {
            "csrf_token": session.get("csrf_token", ""),
            "current_user": {
                "is_authenticated": bool(session.get("user_id")),
                "user_id": session.get("user_id"),
                "name": session.get("user_name"),
                "email": session.get("user_email"),
                "role": session.get("role"),
                "hospital_id": session.get("hospital_id"),
                "hospital_name": session.get("hospital_name"),
            },
        }

    # Health-check route (Milestone 2 requirement)
    @app.route("/health")
    def health_check() -> Any:
        db = get_db()
        hosp_count = db.execute("SELECT COUNT(*) AS cnt FROM hospitals").fetchone()["cnt"]
        return jsonify(
            {
                "status": "healthy",
                "service": "Hospital Resource Finder",
                "city": app.config["DEFAULT_CITY"],
                "hospitals_loaded": hosp_count,
            }
        )

    # Register modular blueprints
    app.register_blueprint(user_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(hospital_bp)
    app.register_blueprint(admin_bp)

    # Accessible error states (Milestone 8 requirement)
    @app.errorhandler(400)
    def bad_request(err: Any) -> Any:
        return render_template("errors/error.html", code=400, title="Bad Request", message=str(err.description)), 400

    @app.errorhandler(403)
    def forbidden(err: Any) -> Any:
        return render_template("errors/error.html", code=403, title="Access Denied", message=str(err.description)), 403

    @app.errorhandler(404)
    def not_found(err: Any) -> Any:
        return render_template("errors/error.html", code=404, title="Page Not Found", message=str(err.description)), 404

    @app.errorhandler(500)
    def server_error(_err: Any) -> Any:
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Unexpected Server Error",
                message="Something went wrong while processing your request. Please try again.",
            ),
            500,
        )

    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", "5000"))
    application.run(host="127.0.0.1", port=port, debug=False)
