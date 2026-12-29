"""Unit tests for Stage 4 Flask endpoints and rendered dashboard template."""

from decimal import Decimal
import unittest
from unittest.mock import patch

import psycopg

from app import create_app
from app.db import DatabaseConfigError


class FakeCursor:
    """Minimal cursor double tracking executed queries and exit state."""

    def __init__(self, rows):
        self._rows = list(rows)
        self.executed = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        return self._rows.pop(0)


class FakeConnection:
    """Minimal connection double tracking cursor creation and exit state."""

    def __init__(self, rows):
        self.cursor_obj = FakeCursor(rows)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def cursor(self):
        return self.cursor_obj


class FlaskAppTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()

    def test_health_ok(self):
        conn = FakeConnection([("ev_charging",)])
        with patch("app.get_connection", return_value=conn) as mock_get_conn:
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {
                "status": "ok",
                "database": "connected",
                "database_name": "ev_charging",
            },
        )
        mock_get_conn.assert_called_once_with(read_only=True)
        self.assertTrue(conn.cursor_obj.closed)
        self.assertTrue(conn.closed)

    def test_health_missing_config_returns_503(self):
        error = DatabaseConfigError(
            "Missing required environment variable(s): PGHOST, PGPORT."
        )
        with patch("app.get_connection", side_effect=error):
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        payload = response.get_json()
        self.assertEqual(payload["status"], "error")
        self.assertEqual(payload["database"], "unavailable")
        self.assertIn("Missing required environment variable(s)", payload["error"])

    def test_health_db_error_hides_credentials(self):
        secret = "SUPER_SECRET_PASSWORD_SENTINEL"
        error = psycopg.OperationalError(f"connection failed password={secret}")
        with patch("app.get_connection", side_effect=error):
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        body = response.get_data(as_text=True)
        self.assertNotIn(secret, body)
        self.assertEqual(
            response.get_json(),
            {
                "status": "error",
                "database": "unavailable",
                "error": "Database error (OperationalError).",
            },
        )

    def test_dashboard_renders_html_with_metrics_and_local_bootstrap(self):
        conn = FakeConnection(
            [
                (6,),
                (12, 11),
                (5, 12, 3),
                (Decimal("51.00"),),
            ]
        )
        with patch("app.get_connection", return_value=conn) as mock_get_conn:
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.content_type)
        html = response.get_data(as_text=True)

        # Offline local assets only (no CDN URLs).
        self.assertIn("/static/vendor/bootstrap/bootstrap.min.css", html)
        self.assertIn("/static/vendor/bootstrap/bootstrap.bundle.min.js", html)
        self.assertIn("/static/css/style.css", html)
        self.assertNotIn("cdn.jsdelivr.net", html)

        # Navigation, title, footer, and live DB-driven values.
        self.assertIn("Bengaluru EV Charging", html)
        self.assertIn("Total Stations", html)
        self.assertIn("Total Charging Points", html)
        self.assertIn("Operational Points", html)
        self.assertIn("Total Energy Delivered", html)
        self.assertIn("51.00", html)
        self.assertIn("BOOKED", html)
        self.assertIn("COMPLETED", html)
        self.assertIn("CANCELLED", html)
        self.assertIn("Total: 20", html)
        self.assertIn("26MCA1PCDB", html)

        mock_get_conn.assert_called_once_with(read_only=True)
        self.assertEqual(conn.cursor_obj.executed[1][1], ("OPERATIONAL",))
        self.assertEqual(
            conn.cursor_obj.executed[2][1],
            ("BOOKED", "COMPLETED", "CANCELLED"),
        )
        self.assertTrue(conn.cursor_obj.closed)
        self.assertTrue(conn.closed)

    def test_dashboard_db_error_renders_friendly_message_without_credentials(self):
        secret = "ANOTHER_SECRET_SENTINEL"
        error = psycopg.Error(f"fatal auth failure secret={secret}")
        with patch("app.get_connection", side_effect=error):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 503)
        self.assertIn("text/html", response.content_type)
        html = response.get_data(as_text=True)
        self.assertNotIn(secret, html)
        self.assertIn("Unable to load dashboard data", html)
        self.assertIn("Database error (Error).", html)
        self.assertIn("/health", html)

    def test_dashboard_missing_config_renders_friendly_error(self):
        error = DatabaseConfigError(
            "Missing required environment variable(s): PGHOST, PGPORT."
        )
        with patch("app.get_connection", side_effect=error):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 503)
        html = response.get_data(as_text=True)
        self.assertIn("Unable to load dashboard data", html)
        self.assertIn("Missing required environment variable(s)", html)

    def test_dashboard_empty_database_renders_zeros(self):
        conn = FakeConnection(
            [
                (0,),
                (0, 0),
                (0, 0, 0),
                (Decimal("0"),),
            ]
        )
        with patch("app.get_connection", return_value=conn):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("0.00", html)
        self.assertIn("Total: 0", html)

    def test_local_bootstrap_assets_served(self):
        for asset_path in (
            "/static/vendor/bootstrap/bootstrap.min.css",
            "/static/vendor/bootstrap/bootstrap.bundle.min.js",
            "/static/css/style.css",
        ):
            with self.client.get(asset_path) as resp:
                self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
