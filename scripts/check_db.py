"""Read-only PostgreSQL connectivity and schema check script.

Usage (from project root, with .venv active and PG* env vars set):
    python scripts/check_db.py
"""

from pathlib import Path
import sys

# Ensure project root is importable when invoked as `python scripts/check_db.py`.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import psycopg

from app.db import DatabaseConfigError, get_connection

EXPECTED_COUNTS = {
    "ev_users": 8,
    "stations": 6,
    "charging_points": 12,
    "reservations": 20,
    "charging_sessions": 12,
}

REQUIRED_VIEWS = (
    "v_reservation_details",
    "v_station_daily_energy",
)


def main() -> int:
    try:
        conn = get_connection(read_only=True)
    except DatabaseConfigError as exc:
        print(f"Connectivity: FAIL\nConfiguration error: {exc}")
        return 1
    except psycopg.Error as exc:
        error_type = type(exc).__name__
        print(f"Connectivity: FAIL\nDatabase connection error ({error_type}).")
        return 1

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database(), version();")
                db_name, pg_version = cur.fetchone()

                print("Connectivity: PASS")
                print(f"Database: {db_name}")
                print(f"PostgreSQL version: {pg_version}")

                print("\nTable row counts:")
                counts_match = True
                for table_name, expected in EXPECTED_COUNTS.items():
                    # Table names come strictly from the static EXPECTED_COUNTS dict.
                    cur.execute(f"SELECT COUNT(*) FROM public.{table_name};")
                    actual = cur.fetchone()[0]
                    status = "OK" if actual == expected else f"expected {expected}"
                    if actual != expected:
                        counts_match = False
                    print(f"  - {table_name}: {actual} ({status})")

                cur.execute(
                    """
                    SELECT table_name
                    FROM information_schema.views
                    WHERE table_schema = %s
                      AND table_name = ANY(%s)
                    ORDER BY table_name;
                    """,
                    ("public", list(REQUIRED_VIEWS)),
                )
                found_views = {row[0] for row in cur.fetchall()}

                print("\nAnalytics views:")
                missing_views = [v for v in REQUIRED_VIEWS if v not in found_views]
                for view_name in REQUIRED_VIEWS:
                    state = "PRESENT" if view_name in found_views else "MISSING"
                    print(f"  - {view_name}: {state}")

                views_ok = not missing_views
                print(f"Analytics views: {'PASS' if views_ok else 'FAIL'}")

                if not counts_match:
                    print("\nNote: One or more table counts differ from the initial sample data.")

                return 0 if views_ok else 2
    except psycopg.Error as exc:
        error_type = type(exc).__name__
        print(f"Query error ({error_type}) while checking database objects.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
