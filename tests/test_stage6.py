"""Unit tests for Stage 6 Energy Analytics route, filters, and calculations."""

from datetime import date, datetime
from decimal import Decimal
import unittest
from unittest.mock import patch

import psycopg

from app import create_app
from app.routes_analytics import compute_utilisation_rows


class ScriptedCursor:
    def __init__(self, script):
        self.script = list(script)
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
        return self.script.pop(0)

    def fetchall(self):
        return self.script.pop(0)


class ScriptedConnection:
    def __init__(self, script):
        self.cursor_obj = ScriptedCursor(script)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def cursor(self):
        return self.cursor_obj


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only-key"})
        self.client = self.app.test_client()

    def test_compute_utilisation_matches_q09(self):
        rows = [
            (1, "Whitefield Charge Hub", 2, 4),
            (2, "Electronic City Charge Hub", 2, 2),
            (5, "Hebbal Charge Hub", 2, 1),
        ]
        result = compute_utilisation_rows(rows, days=5)
        self.assertEqual(result[0]["capacity_slots"], 240)
        self.assertEqual(result[0]["utilisation_pct"], 1.67)
        self.assertEqual(result[1]["utilisation_pct"], 0.83)
        self.assertEqual(result[2]["utilisation_pct"], 0.42)

        zero_days = compute_utilisation_rows(rows, days=0)
        self.assertEqual(zero_days[0]["utilisation_pct"], 0.0)

    def test_analytics_renders_views_and_q09_assumption(self):
        conn = ScriptedConnection(
            [
                (5, 12, 3, Decimal("51.00"), date(2026, 12, 15), date(2026, 12, 19)),
                [
                    (1, "Whitefield Charge Hub", "Whitefield", 4, Decimal("16.00")),
                    (2, "Electronic City Charge Hub", "Electronic City", 2, Decimal("9.00")),
                ],
                [
                    (date(2026, 12, 15), 3, Decimal("12.00")),
                    (date(2026, 12, 16), 3, Decimal("13.50")),
                ],
                [
                    (1, "Whitefield Charge Hub", 2, 4),
                    (2, "Electronic City Charge Hub", 2, 2),
                ],
            ]
        )
        with patch("app.routes_analytics.get_connection", return_value=conn) as mock_conn:
            resp = self.client.get("/analytics")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        mock_conn.assert_called_once_with(read_only=True)
        self.assertIn("51.00", html)
        self.assertIn("Whitefield Charge Hub", html)
        self.assertIn("16.00", html)
        self.assertIn("2026-12-15", html)
        self.assertIn("1.67%", html)
        self.assertIn("Window: 5 days", html)
        self.assertIn("24-hour daily availability", html)
        self.assertIn('href="/analytics"', html)
        self.assertTrue(conn.closed)

    def test_analytics_date_filters_use_parameterised_sql(self):
        conn = ScriptedConnection(
            [
                (0, 12, 0, Decimal("51.00"), date(2026, 12, 15), date(2026, 12, 19)),
                [(1, "Whitefield Charge Hub", "Whitefield", 4, Decimal("16.00"))],
                [(date(2026, 12, 15), 3, Decimal("12.00"))],
                [(1, "Whitefield Charge Hub", 2, 4)],
            ]
        )
        with patch("app.routes_analytics.get_connection", return_value=conn):
            resp = self.client.get("/analytics?start_date=2026-12-15&end_date=2026-12-19")

        self.assertEqual(resp.status_code, 200)
        summary_sql, summary_params = conn.cursor_obj.executed[0]
        self.assertIn("slot_start >= %s", summary_sql)
        self.assertIn("slot_start < %s", summary_sql)
        self.assertIn(datetime(2026, 12, 15, 0, 0), summary_params)
        self.assertIn(datetime(2026, 12, 20, 0, 0), summary_params)

        daily_sql, daily_params = conn.cursor_obj.executed[2]
        self.assertIn("usage_date >= %s", daily_sql)
        self.assertIn("usage_date <= %s", daily_sql)
        self.assertEqual(daily_params, (date(2026, 12, 15), date(2026, 12, 19)))

    def test_analytics_invalid_date_and_reversed_range(self):
        bad_resp = self.client.get("/analytics?start_date=not-a-date")
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn("valid date", bad_resp.get_data(as_text=True))

        rev_resp = self.client.get("/analytics?start_date=2026-12-20&end_date=2026-12-10")
        self.assertEqual(rev_resp.status_code, 400)
        self.assertIn("cannot be earlier than start date", rev_resp.get_data(as_text=True))

    def test_analytics_empty_results_handled_gracefully(self):
        conn = ScriptedConnection(
            [
                (0, 0, 0, Decimal("0"), None, None),
                [],
                [],
                [],
            ]
        )
        with patch("app.routes_analytics.get_connection", return_value=conn):
            resp = self.client.get("/analytics?start_date=2030-01-01&end_date=2030-01-05")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("0.00", html)
        self.assertIn("No completed charging sessions in the selected date range.", html)
        self.assertIn("No utilisation data available for the selected date range.", html)

    def test_analytics_db_error_hides_credentials(self):
        secret = "ANALYTICS_SECRET_SENTINEL"
        with patch(
            "app.routes_analytics.get_connection",
            side_effect=psycopg.OperationalError(f"auth failed password={secret}"),
        ):
            resp = self.client.get("/analytics")

        self.assertEqual(resp.status_code, 503)
        html = resp.get_data(as_text=True)
        self.assertNotIn(secret, html)
        self.assertIn("Unable to load analytics data.", html)


if __name__ == "__main__":
    unittest.main()
