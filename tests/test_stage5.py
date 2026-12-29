"""Unit tests for Stage 5 stations, operator, reservations, and sessions."""

from datetime import date, datetime
from decimal import Decimal
import unittest
from unittest.mock import patch

import psycopg

from app import create_app
from app.validators import (
    CONNECTOR_TYPES,
    OPERATIONAL_STATUSES,
    parse_choice,
    parse_date,
    parse_positive_decimal,
    parse_positive_int,
    parse_required_text,
    parse_slot_start,
    validate_session_times,
)


class ScriptedCursor:
    """Cursor double returning queued fetchone/fetchall results or raising."""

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
        if self.script and isinstance(self.script[0], Exception):
            raise self.script.pop(0)

    def fetchone(self):
        return self.script.pop(0)

    def fetchall(self):
        return self.script.pop(0)


class ScriptedConnection:
    """Connection double tracking commits/rollbacks via __exit__."""

    def __init__(self, script):
        self.cursor_obj = ScriptedCursor(script)
        self.closed = False
        self.rolled_back = False
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        if exc_type is not None:
            self.rolled_back = True
        else:
            self.committed = True
        return False

    def cursor(self):
        return self.cursor_obj


class ValidatorTests(unittest.TestCase):
    def test_parse_positive_int(self):
        self.assertEqual(parse_positive_int("3", "ID"), (3, None))
        self.assertIsNotNone(parse_positive_int("0", "ID")[1])
        self.assertIsNotNone(parse_positive_int("-2", "ID")[1])
        self.assertIsNotNone(parse_positive_int("abc", "ID")[1])
        self.assertIsNotNone(parse_positive_int("", "ID")[1])

    def test_parse_required_text(self):
        self.assertEqual(parse_required_text(" Whitefield ", "Locality", 80), ("Whitefield", None))
        self.assertIsNotNone(parse_required_text("   ", "Locality", 80)[1])
        self.assertIsNotNone(parse_required_text("x" * 81, "Locality", 80)[1])

    def test_parse_positive_decimal(self):
        self.assertEqual(parse_positive_decimal("7.4", "Power"), (Decimal("7.40"), None))
        self.assertIsNotNone(parse_positive_decimal("0", "Power")[1])
        self.assertIsNotNone(parse_positive_decimal("-5", "Power")[1])
        self.assertIsNotNone(parse_positive_decimal("1.234", "Power")[1])
        self.assertIsNotNone(parse_positive_decimal("NaN", "Power")[1])

    def test_parse_choice(self):
        self.assertEqual(parse_choice("ccs2", CONNECTOR_TYPES, "Connector"), ("CCS2", None))
        self.assertIsNotNone(parse_choice("TYPE1", CONNECTOR_TYPES, "Connector")[1])
        self.assertEqual(
            parse_choice("OUT_OF_SERVICE", OPERATIONAL_STATUSES, "Status"),
            ("OUT_OF_SERVICE", None),
        )

    def test_parse_date(self):
        self.assertEqual(parse_date("2026-12-23"), (date(2026, 12, 23), None))
        self.assertIsNotNone(parse_date("2026-99-99")[1])

    def test_parse_slot_start(self):
        self.assertEqual(parse_slot_start("2026-12-30T10:00"), (datetime(2026, 12, 30, 10, 0), None))
        self.assertIsNotNone(parse_slot_start("2026-12-30T10:30")[1])
        self.assertIsNotNone(parse_slot_start("bad-date")[1])

    def test_validate_session_times(self):
        slot = datetime(2026, 12, 30, 10, 0)
        self.assertEqual(
            validate_session_times(slot, datetime(2026, 12, 30, 10, 5), datetime(2026, 12, 30, 10, 50)),
            [],
        )
        self.assertTrue(
            validate_session_times(slot, datetime(2026, 12, 30, 10, 40), datetime(2026, 12, 30, 10, 20))
        )
        self.assertTrue(
            validate_session_times(slot, datetime(2026, 12, 30, 9, 55), datetime(2026, 12, 30, 10, 30))
        )
        self.assertTrue(
            validate_session_times(slot, datetime(2026, 12, 30, 10, 10), datetime(2026, 12, 30, 11, 5))
        )


class Stage5RouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only-key"})
        self.client = self.app.test_client()

    def test_navigation_links_enabled(self):
        conn = ScriptedConnection(
            [
                [("Whitefield",)],
                [(1, "Whitefield Charge Hub", "Whitefield", "ITPL Rd", 2, 2)],
            ]
        )
        with patch("app.routes_stations.get_connection", return_value=conn):
            resp = self.client.get("/stations/")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('href="/stations/"', html)
        self.assertIn('href="/reservations/"', html)
        self.assertIn('href="/analytics"', html)
        self.assertIn('href="/health"', html)
        self.assertIn("Whitefield Charge Hub", html)

    def test_stations_filter_by_locality_uses_parameterised_sql(self):
        conn = ScriptedConnection(
            [
                [("Indiranagar",), ("Whitefield",)],
                [(1, "Whitefield Charge Hub", "Whitefield", "ITPL Rd", 2, 2)],
            ]
        )
        with patch("app.routes_stations.get_connection", return_value=conn):
            resp = self.client.get("/stations/?locality=Whitefield")

        self.assertEqual(resp.status_code, 200)
        _, params = conn.cursor_obj.executed[1]
        self.assertEqual(params, ("OPERATIONAL", "Whitefield"))
        self.assertTrue(conn.closed)

    def test_station_detail_shows_hourly_slots_and_states(self):
        conn = ScriptedConnection(
            [
                (6, "Marathahalli Charge Hub", "Marathahalli", "ORR, Bengaluru"),
                [
                    (11, 6, "CCS2", Decimal("50.00"), "OPERATIONAL"),
                    (12, 6, "TYPE2", Decimal("7.40"), "OUT_OF_SERVICE"),
                ],
                [(11, datetime(2026, 12, 24, 15, 0), "BOOKED")],
            ]
        )
        with patch("app.routes_stations.get_connection", return_value=conn):
            resp = self.client.get("/stations/6?date=2026-12-24")

        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("15:00 · Booked", html)
        self.assertIn("10:00 · Offline", html)
        self.assertIn("slot_start=2026-12-24T10:00", html)

    def test_station_create_and_validation(self):
        # Invalid empty station name -> 400
        bad_resp = self.client.post("/stations/new", data={"name": "  ", "locality": "Hebbal", "address": "Main Rd"})
        self.assertEqual(bad_resp.status_code, 400)

        # Valid station creation -> redirect
        conn = ScriptedConnection([(7,)])
        with patch("app.routes_stations.get_connection", return_value=conn):
            ok_resp = self.client.post(
                "/stations/new",
                data={"name": "Koramangala Hub", "locality": "Koramangala", "address": "80 Feet Rd"},
            )
        self.assertEqual(ok_resp.status_code, 302)
        self.assertIn("/stations/7", ok_resp.location)
        self.assertEqual(
            conn.cursor_obj.executed[0][1],
            ("Koramangala Hub", "Koramangala", "80 Feet Rd"),
        )
        self.assertTrue(conn.committed)

    def test_point_status_update_preserves_history(self):
        conn = ScriptedConnection([(11,)])
        with patch("app.routes_stations.get_connection", return_value=conn):
            resp = self.client.post(
                "/stations/6/points/11/status",
                data={"operational_status": "OUT_OF_SERVICE"},
            )
        self.assertEqual(resp.status_code, 302)
        sql, params = conn.cursor_obj.executed[0]
        self.assertIn("UPDATE charging_points", sql)
        self.assertNotIn("DELETE", sql.upper())
        self.assertEqual(params, ("OUT_OF_SERVICE", 11, 6))
        self.assertTrue(conn.committed)

    def test_create_reservation_validation_and_conflict(self):
        options_conn = ScriptedConnection(
            [
                [(1, "Asha Rao", "asha@example.com")],
                [(1, "Whitefield Charge Hub", "Whitefield", "CCS2", Decimal("60.00"), "OPERATIONAL")],
            ]
        )
        # Non-exact hour rejected without inserting
        with patch("app.routes_reservations.get_connection", return_value=options_conn):
            resp = self.client.post(
                "/reservations/new",
                data={"user_id": "1", "point_id": "1", "slot_start": "2026-12-30T10:30"},
            )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("exactly on the hour", resp.get_data(as_text=True))

        # UniqueViolation (uq_reservation_slot) -> 409 friendly conflict
        conflict_options = ScriptedConnection(
            [
                [(1, "Asha Rao", "asha@example.com")],
                [(1, "Whitefield Charge Hub", "Whitefield", "CCS2", Decimal("60.00"), "OPERATIONAL")],
            ]
        )
        conflict_insert = ScriptedConnection([psycopg.errors.UniqueViolation("duplicate slot")])
        with patch(
            "app.routes_reservations.get_connection",
            side_effect=[conflict_options, conflict_insert],
        ):
            resp = self.client.post(
                "/reservations/new",
                data={"user_id": "1", "point_id": "1", "slot_start": "2026-12-30T10:00"},
            )
        self.assertEqual(resp.status_code, 409)
        self.assertIn("Booking conflict", resp.get_data(as_text=True))
        self.assertTrue(conflict_insert.rolled_back)

        # RaiseException (OUT_OF_SERVICE trigger) -> 400 friendly error
        oos_options = ScriptedConnection(
            [
                [(1, "Asha Rao", "asha@example.com")],
                [(12, "Marathahalli Charge Hub", "Marathahalli", "TYPE2", Decimal("7.40"), "OUT_OF_SERVICE")],
            ]
        )
        oos_insert = ScriptedConnection([psycopg.errors.RaiseException("Charging point 12 is unavailable")])
        with patch(
            "app.routes_reservations.get_connection",
            side_effect=[oos_options, oos_insert],
        ):
            resp = self.client.post(
                "/reservations/new",
                data={"user_id": "1", "point_id": "12", "slot_start": "2026-12-30T10:00"},
            )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("out of service", resp.get_data(as_text=True))
        self.assertTrue(oos_insert.rolled_back)

    def test_cancel_booked_vs_completed_reservation(self):
        # BOOKED -> CANCELLED succeeds
        cancel_conn = ScriptedConnection([(13,)])
        with patch("app.routes_reservations.get_connection", return_value=cancel_conn):
            resp = self.client.post("/reservations/13/cancel")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(cancel_conn.cursor_obj.executed[0][1], ("CANCELLED", 13, "BOOKED"))
        self.assertTrue(cancel_conn.committed)

        # COMPLETED -> rejected with 400
        completed_conn = ScriptedConnection([None, ("COMPLETED",)])
        with patch("app.routes_reservations.get_connection", return_value=completed_conn):
            resp = self.client.post("/reservations/1/cancel")
        self.assertEqual(resp.status_code, 400)

        # Missing reservation -> 404
        missing_conn = ScriptedConnection([None, None])
        with patch("app.routes_reservations.get_connection", return_value=missing_conn):
            resp = self.client.post("/reservations/999/cancel")
        self.assertEqual(resp.status_code, 404)

    def test_complete_reservation_single_transaction_and_slot_validation(self):
        res_row = (
            13,
            "Arjun Kumar",
            "Whitefield Charge Hub",
            "Whitefield",
            1,
            "CCS2",
            datetime(2026, 12, 23, 9, 0),
            "BOOKED",
        )

        # Out-of-slot end time -> 400 without opening write transaction
        read_conn_bad = ScriptedConnection([res_row])
        with patch("app.routes_reservations.get_connection", return_value=read_conn_bad):
            bad_resp = self.client.post(
                "/reservations/13/complete",
                data={
                    "start_time": "2026-12-23T09:10",
                    "end_time": "2026-12-23T10:15",
                    "energy_kwh": "4.5",
                },
            )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertIn("must fit within the reserved slot", bad_resp.get_data(as_text=True))

        # Valid session -> single transaction updates reservation AND inserts session
        read_conn_ok = ScriptedConnection([res_row])
        tx_conn = ScriptedConnection([(datetime(2026, 12, 23, 9, 0), "BOOKED")])
        with patch(
            "app.routes_reservations.get_connection",
            side_effect=[read_conn_ok, tx_conn],
        ):
            ok_resp = self.client.post(
                "/reservations/13/complete",
                data={
                    "start_time": "2026-12-23T09:05",
                    "end_time": "2026-12-23T09:50",
                    "energy_kwh": "4.50",
                },
            )
        self.assertEqual(ok_resp.status_code, 302)
        self.assertEqual(len(tx_conn.cursor_obj.executed), 3)
        self.assertIn("FOR UPDATE", tx_conn.cursor_obj.executed[0][0])
        self.assertIn("UPDATE reservations", tx_conn.cursor_obj.executed[1][0])
        self.assertEqual(tx_conn.cursor_obj.executed[1][1], ("COMPLETED", 13, "BOOKED"))
        self.assertIn("INSERT INTO charging_sessions", tx_conn.cursor_obj.executed[2][0])
        self.assertEqual(
            tx_conn.cursor_obj.executed[2][1],
            (13, datetime(2026, 12, 23, 9, 5), datetime(2026, 12, 23, 9, 50), Decimal("4.50")),
        )
        self.assertTrue(tx_conn.committed)
        self.assertTrue(tx_conn.closed)

        # DB failure inside transaction triggers rollback cleanly
        read_conn_err = ScriptedConnection([res_row])
        tx_conn_err = ScriptedConnection(
            [
                (datetime(2026, 12, 23, 9, 0), "BOOKED"),
                psycopg.errors.CheckViolation("energy_kwh must be > 0"),
            ]
        )
        with patch(
            "app.routes_reservations.get_connection",
            side_effect=[read_conn_err, tx_conn_err],
        ):
            err_resp = self.client.post(
                "/reservations/13/complete",
                data={
                    "start_time": "2026-12-23T09:05",
                    "end_time": "2026-12-23T09:50",
                    "energy_kwh": "4.50",
                },
            )
        self.assertEqual(err_resp.status_code, 400)
        self.assertTrue(tx_conn_err.rolled_back)
        self.assertFalse(tx_conn_err.committed)


if __name__ == "__main__":
    unittest.main()
