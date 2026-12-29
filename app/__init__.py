"""Flask application factory for the EV Charging System.

Stage 6 adds the Energy Analytics screen at GET /analytics alongside Stations,
Charging Points, Reservations, Session Completion, Dashboard, and /health.
"""

import os

from flask import Flask, jsonify, render_template
import psycopg

from app.db import DatabaseConfigError, get_connection
from app.routes_analytics import analytics_bp
from app.routes_reservations import reservations_bp
from app.routes_stations import stations_bp


def _database_error_message(exc: Exception) -> str:
    """Return a sanitized error message without exposing credentials."""
    if isinstance(exc, DatabaseConfigError):
        return str(exc)

    error_type = type(exc).__name__
    return f"Database error ({error_type})."


def _database_error_response(exc: Exception):
    """Return a sanitized 503 JSON response without leaking credentials."""
    return (
        jsonify(
            {
                "status": "error",
                "database": "unavailable",
                "error": _database_error_message(exc),
            }
        ),
        503,
    )


def _fetch_dashboard_stats() -> dict:
    """Query PostgreSQL for live dashboard summary statistics."""
    with get_connection(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM stations;")
            total_stations = cur.fetchone()[0]

            cur.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM(CASE WHEN operational_status = %s THEN 1 ELSE 0 END), 0)
                FROM charging_points;
                """,
                ("OPERATIONAL",),
            )
            total_points, operational_points = cur.fetchone()

            cur.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0)
                FROM reservations;
                """,
                ("BOOKED", "COMPLETED", "CANCELLED"),
            )
            booked_count, completed_count, cancelled_count = cur.fetchone()

            cur.execute("SELECT COALESCE(SUM(energy_kwh), 0) FROM charging_sessions;")
            total_energy_kwh = cur.fetchone()[0]

    return {
        "total_stations": int(total_stations),
        "total_charging_points": int(total_points),
        "operational_charging_points": int(operational_points),
        "reservations_by_status": {
            "BOOKED": int(booked_count),
            "COMPLETED": int(completed_count),
            "CANCELLED": int(cancelled_count),
        },
        "total_energy_kwh": float(round(total_energy_kwh, 2)),
    }


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or os.urandom(32)

    if test_config is not None:
        app.config.update(test_config)

    app.register_blueprint(stations_bp)
    app.register_blueprint(reservations_bp)
    app.register_blueprint(analytics_bp)

    @app.get("/health")
    def health():
        """Report application and PostgreSQL connectivity status."""
        try:
            with get_connection(read_only=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT current_database();")
                    db_name = cur.fetchone()[0]
        except (DatabaseConfigError, psycopg.Error) as exc:
            return _database_error_response(exc)

        return jsonify(
            {
                "status": "ok",
                "database": "connected",
                "database_name": db_name,
            }
        )

    @app.get("/")
    def dashboard():
        """Render the HTML dashboard with live database-driven statistics."""
        try:
            stats = _fetch_dashboard_stats()
        except (DatabaseConfigError, psycopg.Error) as exc:
            return (
                render_template(
                    "dashboard.html",
                    stats=None,
                    db_error=_database_error_message(exc),
                ),
                503,
            )

        return render_template("dashboard.html", stats=stats, db_error=None)

    return app
