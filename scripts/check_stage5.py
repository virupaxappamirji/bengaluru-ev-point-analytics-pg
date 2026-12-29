"""Live PostgreSQL verification for Phase 6, Stage 5 using rollback-only transactions.

Checks:
  1. Read-only Flask page checks (/health, /, /stations, /stations/<id>, /reservations).
  2. Operator edits (add/edit station, add/edit charging point, toggle status).
  3. Booking, duplicate slot conflict (uq_reservation_slot), and OUT_OF_SERVICE trigger.
  4. Cancellation and slot re-booking on the released slot.
  5. Session recording and deferred constraint validation (SET CONSTRAINTS ALL IMMEDIATE)
     BEFORE rolling back.
  6. Post-rollback row count comparison confirming zero persistent changes.

Usage (from project root, with .venv active and PG* env vars already set):
    python scripts/check_stage5.py
"""

from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import psycopg

from app import create_app
from app.db import DatabaseConfigError, get_connection

TABLES = (
    "ev_users",
    "stations",
    "charging_points",
    "reservations",
    "charging_sessions",
)


def _table_counts(cur) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in TABLES:
        # Table names come strictly from the static TABLES tuple.
        cur.execute(f"SELECT COUNT(*) FROM public.{table};")
        counts[table] = cur.fetchone()[0]
    return counts


def _expect_error(cur, savepoint: str, label: str, expected_exc, action) -> None:
    """Run action inside a savepoint and verify it raises expected_exc."""
    cur.execute(f"SAVEPOINT {savepoint};")
    try:
        action()
    except expected_exc:
        cur.execute(f"ROLLBACK TO SAVEPOINT {savepoint};")
        cur.execute(f"RELEASE SAVEPOINT {savepoint};")
        print(f"  [PASS] {label}")
        return
    except psycopg.Error as exc:
        cur.execute(f"ROLLBACK TO SAVEPOINT {savepoint};")
        cur.execute(f"RELEASE SAVEPOINT {savepoint};")
        raise AssertionError(
            f"{label}: expected {expected_exc.__name__}, got {type(exc).__name__}"
        ) from exc

    cur.execute(f"ROLLBACK TO SAVEPOINT {savepoint};")
    cur.execute(f"RELEASE SAVEPOINT {savepoint};")
    raise AssertionError(f"{label}: expected {expected_exc.__name__}, but no error was raised")


def _check_pages(first_station_id: int) -> None:
    print("1. Flask page checks (live DB, read-only):")
    client = create_app({"TESTING": True}).test_client()
    routes = (
        ("/health", 200),
        ("/", 200),
        ("/stations/", 200),
        ("/stations/?locality=Whitefield", 200),
        (f"/stations/{first_station_id}?date=2026-12-23", 200),
        ("/reservations/", 200),
        ("/reservations/?status=BOOKED", 200),
        ("/reservations/new", 200),
    )
    for path, expected_status in routes:
        with client.get(path) as resp:
            if resp.status_code != expected_status:
                raise AssertionError(
                    f"GET {path}: expected {expected_status}, got {resp.status_code}"
                )
        print(f"  [PASS] GET {path} -> {expected_status}")


def _check_rollback_workflows(cur) -> None:
    cur.execute("SELECT user_id FROM ev_users ORDER BY user_id LIMIT 1;")
    user_row = cur.fetchone()
    if not user_row:
        raise AssertionError("At least one row in ev_users is required for live checks.")
    user_id = user_row[0]

    print("\n2. Operator edits (inside rollback-only transaction):")
    cur.execute(
        """
        INSERT INTO stations (name, locality, address)
        VALUES (%s, %s, %s)
        RETURNING station_id;
        """,
        ("Stage5 Temp Station", "Koramangala", "Temp Verification Address"),
    )
    station_id = cur.fetchone()[0]
    cur.execute(
        "UPDATE stations SET locality = %s WHERE station_id = %s;",
        ("BTM Layout", station_id),
    )
    print("  [PASS] Insert and update station")

    cur.execute(
        """
        INSERT INTO charging_points (station_id, connector_type, power_kw, operational_status)
        VALUES (%s, %s, %s, %s)
        RETURNING point_id;
        """,
        (station_id, "CCS2", Decimal("50.00"), "OPERATIONAL"),
    )
    point_id = cur.fetchone()[0]
    cur.execute(
        """
        UPDATE charging_points
        SET connector_type = %s, power_kw = %s
        WHERE point_id = %s AND station_id = %s;
        """,
        ("TYPE2", Decimal("22.00"), point_id, station_id),
    )
    print("  [PASS] Insert and update charging point")

    slot_start = datetime(2099, 1, 15, 10, 0)

    # Toggle point to OUT_OF_SERVICE and verify trigger blocks booking.
    cur.execute(
        """
        UPDATE charging_points
        SET operational_status = %s
        WHERE point_id = %s AND station_id = %s;
        """,
        ("OUT_OF_SERVICE", point_id, station_id),
    )

    def _book_offline():
        cur.execute(
            """
            INSERT INTO reservations (user_id, point_id, slot_start, status)
            VALUES (%s, %s, %s, %s);
            """,
            (user_id, point_id, slot_start, "BOOKED"),
        )

    _expect_error(
        cur,
        "sp_oos_booking",
        "OUT_OF_SERVICE point rejected by booking_point_check trigger",
        psycopg.errors.RaiseException,
        _book_offline,
    )

    # Restore point to OPERATIONAL for booking checks.
    cur.execute(
        """
        UPDATE charging_points
        SET operational_status = %s
        WHERE point_id = %s AND station_id = %s;
        """,
        ("OPERATIONAL", point_id, station_id),
    )
    print("  [PASS] Toggle charging point status (OUT_OF_SERVICE -> OPERATIONAL)")

    print("\n3. Booking, conflict, and cancellation:")
    cur.execute(
        """
        INSERT INTO reservations (user_id, point_id, slot_start, status)
        VALUES (%s, %s, %s, %s)
        RETURNING reservation_id;
        """,
        (user_id, point_id, slot_start, "BOOKED"),
    )
    first_res_id = cur.fetchone()[0]
    print("  [PASS] Create BOOKED reservation")

    def _duplicate_booking():
        cur.execute(
            """
            INSERT INTO reservations (user_id, point_id, slot_start, status)
            VALUES (%s, %s, %s, %s);
            """,
            (user_id, point_id, slot_start, "BOOKED"),
        )

    _expect_error(
        cur,
        "sp_dup_booking",
        "Duplicate active slot rejected by uq_reservation_slot",
        psycopg.errors.UniqueViolation,
        _duplicate_booking,
    )

    cur.execute(
        """
        UPDATE reservations
        SET status = %s
        WHERE reservation_id = %s AND status = %s
        RETURNING reservation_id;
        """,
        ("CANCELLED", first_res_id, "BOOKED"),
    )
    if cur.fetchone() is None:
        raise AssertionError("Expected BOOKED reservation to cancel cleanly.")
    print("  [PASS] Cancel BOOKED reservation")

    cur.execute(
        """
        INSERT INTO reservations (user_id, point_id, slot_start, status)
        VALUES (%s, %s, %s, %s)
        RETURNING reservation_id;
        """,
        (user_id, point_id, slot_start, "BOOKED"),
    )
    second_res_id = cur.fetchone()[0]
    print("  [PASS] Re-book released slot after cancellation")

    print("\n4. Session recording and deferred constraints (validated before rollback):")

    def _complete_without_session():
        cur.execute(
            "UPDATE reservations SET status = %s WHERE reservation_id = %s;",
            ("COMPLETED", second_res_id),
        )
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE;")

    _expect_error(
        cur,
        "sp_missing_session",
        "Deferred trigger rejects COMPLETED reservation without session",
        psycopg.errors.RaiseException,
        _complete_without_session,
    )

    def _complete_out_of_slot():
        cur.execute(
            "UPDATE reservations SET status = %s WHERE reservation_id = %s;",
            ("COMPLETED", second_res_id),
        )
        cur.execute(
            """
            INSERT INTO charging_sessions (reservation_id, start_time, end_time, energy_kwh)
            VALUES (%s, %s, %s, %s);
            """,
            (
                second_res_id,
                slot_start + timedelta(minutes=10),
                slot_start + timedelta(hours=1, minutes=15),
                Decimal("4.25"),
            ),
        )
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE;")

    _expect_error(
        cur,
        "sp_out_of_slot",
        "Deferred trigger rejects session extending beyond reserved hour",
        psycopg.errors.RaiseException,
        _complete_out_of_slot,
    )

    cur.execute("SAVEPOINT sp_valid_complete;")
    cur.execute(
        "UPDATE reservations SET status = %s WHERE reservation_id = %s AND status = %s;",
        ("COMPLETED", second_res_id, "BOOKED"),
    )
    cur.execute(
        """
        INSERT INTO charging_sessions (reservation_id, start_time, end_time, energy_kwh)
        VALUES (%s, %s, %s, %s);
        """,
        (
            second_res_id,
            slot_start + timedelta(minutes=5),
            slot_start + timedelta(minutes=50),
            Decimal("4.25"),
        ),
    )
    cur.execute("SET CONSTRAINTS ALL IMMEDIATE;")
    cur.execute("RELEASE SAVEPOINT sp_valid_complete;")
    print("  [PASS] Valid completion + session passes deferred constraint check")


def main() -> int:
    try:
        conn_before = get_connection(read_only=True)
    except DatabaseConfigError as exc:
        print(f"Live Stage 5 check: FAIL\nConfiguration error: {exc}")
        return 1
    except psycopg.Error as exc:
        print(f"Live Stage 5 check: FAIL\nDatabase connection error ({type(exc).__name__}).")
        return 1

    try:
        with conn_before:
            with conn_before.cursor() as cur:
                before_counts = _table_counts(cur)
                cur.execute("SELECT station_id FROM stations ORDER BY station_id LIMIT 1;")
                station_row = cur.fetchone()
                if not station_row:
                    raise AssertionError("At least one station row is required for live checks.")
                first_station_id = station_row[0]

        _check_pages(first_station_id)

        tx_conn = get_connection(autocommit=False)
        try:
            with tx_conn.cursor() as cur:
                _check_rollback_workflows(cur)
        finally:
            tx_conn.rollback()
            tx_conn.close()
        print("\n  [PASS] Transaction rolled back unconditionally")

        with get_connection(read_only=True) as conn_after:
            with conn_after.cursor() as cur:
                after_counts = _table_counts(cur)

        print("\n5. Persistence check (row counts before vs. after):")
        for table in TABLES:
            if before_counts[table] != after_counts[table]:
                raise AssertionError(
                    f"Row count changed for {table}: {before_counts[table]} -> {after_counts[table]}"
                )
            print(f"  [PASS] {table}: {after_counts[table]} (unchanged)")

        print("\nStage 5 live verification: PASS")
        return 0
    except AssertionError as exc:
        print(f"\nStage 5 live verification: FAIL\n{exc}")
        return 1
    except psycopg.Error as exc:
        print(f"\nStage 5 live verification: FAIL\nDatabase error ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
