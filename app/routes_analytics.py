"""Energy analytics routes reusing Phase 5 views and query patterns."""

from datetime import date, datetime, timedelta

from flask import Blueprint, flash, render_template, request
import psycopg

from app.db import DatabaseConfigError, get_connection
from app.validators import parse_date

analytics_bp = Blueprint("analytics", __name__)


def _safe_db_message(exc: Exception) -> str:
    """Return a sanitized database error message without leaking credentials."""
    if isinstance(exc, DatabaseConfigError):
        return str(exc)
    return f"Database error ({type(exc).__name__})."


def compute_utilisation_rows(rows: list[tuple], days: int) -> list[dict]:
    """Calculate station utilisation = completed_slots / (installed_points * days * 24) * 100."""
    results: list[dict] = []
    for station_id, name, points, completed_slots in rows:
        points_int = int(points)
        slots_int = int(completed_slots)
        capacity_slots = points_int * days * 24 if days > 0 else 0
        if capacity_slots > 0:
            pct = round((100.0 * slots_int) / capacity_slots, 2)
        else:
            pct = 0.0
        results.append(
            {
                "station_id": station_id,
                "name": name,
                "installed_points": points_int,
                "completed_slots": slots_int,
                "capacity_slots": capacity_slots,
                "utilisation_pct": pct,
            }
        )
    return results


def _build_slot_filter(
    start_date: date | None, end_date: date | None, column_prefix: str = ""
) -> tuple[list[str], list]:
    """Build parameterised half-open timestamp predicates for slot_start."""
    clauses: list[str] = []
    params: list = []
    col = f"{column_prefix}slot_start"
    if start_date is not None:
        clauses.append(f"{col} >= %s")
        params.append(datetime(start_date.year, start_date.month, start_date.day, 0, 0))
    if end_date is not None:
        end_exclusive = end_date + timedelta(days=1)
        clauses.append(f"{col} < %s")
        params.append(datetime(end_exclusive.year, end_exclusive.month, end_exclusive.day, 0, 0))
    return clauses, params


def _resolve_day_span(
    start_date: date | None,
    end_date: date | None,
    min_completed_date: date | None,
    max_completed_date: date | None,
) -> int:
    """Determine the inclusive number of days used for the utilisation denominator."""
    effective_start = start_date or min_completed_date
    effective_end = end_date or max_completed_date
    if effective_start is None or effective_end is None or effective_end < effective_start:
        return 0
    return (effective_end - effective_start).days + 1


@analytics_bp.get("/analytics")
def analytics():
    """Render the database-driven Energy Analytics page with optional date filters."""
    raw_start = request.args.get("start_date", "")
    raw_end = request.args.get("end_date", "")

    start_date, start_err = parse_date(raw_start, default=None)
    end_date, end_err = parse_date(raw_end, default=None)
    validation_errors: list[str] = []
    if start_err:
        validation_errors.append(f"Start date: {start_err}")
    if end_err:
        validation_errors.append(f"End date: {end_err}")
    if start_date and end_date and end_date < start_date:
        validation_errors.append("End date cannot be earlier than start date.")

    if validation_errors:
        for err in validation_errors:
            flash(err, "danger")
        return (
            render_template(
                "analytics.html",
                data=None,
                start_date=raw_start.strip(),
                end_date=raw_end.strip(),
                db_error=None,
                filter_error=True,
            ),
            400,
        )

    slot_clauses, slot_params = _build_slot_filter(start_date, end_date)
    v_slot_clauses, v_slot_params = _build_slot_filter(start_date, end_date, column_prefix="v.")

    summary_sql = """
        SELECT
            COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0) AS booked,
            COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0) AS completed,
            COALESCE(SUM(CASE WHEN status = %s THEN 1 ELSE 0 END), 0) AS cancelled,
            COALESCE(SUM(CASE WHEN status = %s THEN energy_kwh ELSE 0 END), 0) AS total_kwh,
            MIN(CASE WHEN status = %s THEN CAST(slot_start AS DATE) END) AS min_date,
            MAX(CASE WHEN status = %s THEN CAST(slot_start AS DATE) END) AS max_date
        FROM v_reservation_details
    """
    summary_params: list = [
        "BOOKED",
        "COMPLETED",
        "CANCELLED",
        "COMPLETED",
        "COMPLETED",
        "COMPLETED",
    ]
    if slot_clauses:
        summary_sql += " WHERE " + " AND ".join(slot_clauses)
        summary_params.extend(slot_params)

    # Reuses Q03 pattern against stations LEFT JOIN v_reservation_details.
    station_energy_sql = """
        SELECT
            s.station_id,
            s.name,
            s.locality,
            COUNT(v.session_id) AS sessions,
            COALESCE(SUM(v.energy_kwh), 0) AS total_kwh
        FROM stations s
        LEFT JOIN v_reservation_details v
          ON v.station_id = s.station_id
         AND v.status = %s
    """
    station_energy_params: list = ["COMPLETED"]
    if v_slot_clauses:
        station_energy_sql += " AND " + " AND ".join(v_slot_clauses)
        station_energy_params.extend(v_slot_params)
    station_energy_sql += " GROUP BY s.station_id, s.name, s.locality ORDER BY s.station_id;"

    # Reuses Q04 pattern against v_station_daily_energy.
    daily_clauses: list[str] = []
    daily_params: list = []
    if start_date is not None:
        daily_clauses.append("usage_date >= %s")
        daily_params.append(start_date)
    if end_date is not None:
        daily_clauses.append("usage_date <= %s")
        daily_params.append(end_date)

    daily_sql = """
        SELECT usage_date, SUM(session_count) AS sessions, SUM(total_kwh) AS total_kwh
        FROM v_station_daily_energy
    """
    if daily_clauses:
        daily_sql += " WHERE " + " AND ".join(daily_clauses)
    daily_sql += " GROUP BY usage_date ORDER BY usage_date;"

    # Reuses Q09 pattern: installed points x days x 24h assumption.
    util_where = ["status = %s"] + slot_clauses
    util_params: list = ["COMPLETED"] + slot_params
    util_sql = f"""
        WITH point_counts AS (
            SELECT station_id, COUNT(*) AS points
            FROM charging_points
            GROUP BY station_id
        ), completed AS (
            SELECT station_id, COUNT(*) AS slots
            FROM v_reservation_details
            WHERE {' AND '.join(util_where)}
            GROUP BY station_id
        )
        SELECT s.station_id, s.name, p.points, COALESCE(c.slots, 0) AS completed_slots
        FROM stations s
        JOIN point_counts p ON p.station_id = s.station_id
        LEFT JOIN completed c ON c.station_id = s.station_id
        ORDER BY s.station_id;
    """

    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(summary_sql, tuple(summary_params))
                booked, completed, cancelled, total_kwh, min_date, max_date = cur.fetchone()

                cur.execute(station_energy_sql, tuple(station_energy_params))
                station_energy = [
                    {
                        "station_id": r[0],
                        "name": r[1],
                        "locality": r[2],
                        "sessions": int(r[3]),
                        "total_kwh": float(round(r[4], 2)),
                    }
                    for r in cur.fetchall()
                ]

                cur.execute(daily_sql, tuple(daily_params))
                daily_energy = [
                    {
                        "usage_date": r[0],
                        "sessions": int(r[1]),
                        "total_kwh": float(round(r[2], 2)),
                    }
                    for r in cur.fetchall()
                ]

                cur.execute(util_sql, tuple(util_params))
                util_rows = cur.fetchall()
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "analytics.html",
                data=None,
                start_date=raw_start.strip(),
                end_date=raw_end.strip(),
                db_error=_safe_db_message(exc),
                filter_error=False,
            ),
            503,
        )

    days_in_window = _resolve_day_span(start_date, end_date, min_date, max_date)
    utilisation = compute_utilisation_rows(util_rows, days_in_window)
    max_station_kwh = max((row["total_kwh"] for row in station_energy), default=0.0)

    data = {
        "total_energy_kwh": float(round(total_kwh, 2)),
        "completed_sessions": int(completed),
        "reservations_by_status": {
            "BOOKED": int(booked),
            "COMPLETED": int(completed),
            "CANCELLED": int(cancelled),
        },
        "total_reservations": int(booked) + int(completed) + int(cancelled),
        "station_energy": station_energy,
        "max_station_kwh": max_station_kwh,
        "daily_energy": daily_energy,
        "utilisation": utilisation,
        "days_in_window": days_in_window,
    }

    return render_template(
        "analytics.html",
        data=data,
        start_date=start_date.isoformat() if start_date else "",
        end_date=end_date.isoformat() if end_date else "",
        db_error=None,
        filter_error=False,
    )
