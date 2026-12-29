"""Reservation booking, listing, cancellation, and session completion routes."""

from datetime import timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
import psycopg

from app.db import DatabaseConfigError, get_connection
from app.validators import (
    RESERVATION_STATUSES,
    parse_datetime_local,
    parse_positive_decimal,
    parse_positive_int,
    parse_slot_start,
    validate_session_times,
)

reservations_bp = Blueprint("reservations", __name__, url_prefix="/reservations")


def _safe_db_message(exc: Exception) -> str:
    """Return a sanitized user-friendly database error message."""
    if isinstance(exc, DatabaseConfigError):
        return str(exc)
    return f"Database error ({type(exc).__name__})."


def _load_booking_options():
    """Fetch demo EV users and charging points from PostgreSQL."""
    with get_connection(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, full_name, email FROM ev_users ORDER BY full_name, user_id;"
            )
            users = [{"user_id": r[0], "full_name": r[1], "email": r[2]} for r in cur.fetchall()]

            cur.execute(
                """
                SELECT p.point_id, s.name, s.locality, p.connector_type,
                       p.power_kw, p.operational_status
                FROM charging_points p
                JOIN stations s ON s.station_id = p.station_id
                ORDER BY s.name, p.point_id;
                """
            )
            points = [
                {
                    "point_id": r[0],
                    "station_name": r[1],
                    "locality": r[2],
                    "connector_type": r[3],
                    "power_kw": float(r[4]),
                    "operational_status": r[5],
                }
                for r in cur.fetchall()
            ]
    return users, points


@reservations_bp.get("/")
def list_reservations():
    """List reservations from v_reservation_details with optional status filter."""
    selected_status = (request.args.get("status") or "").strip().upper()
    if selected_status and selected_status not in RESERVATION_STATUSES:
        flash("Invalid status filter ignored.", "warning")
        selected_status = ""

    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                query = """
                    SELECT reservation_id, user_id, full_name, station_id, station_name,
                           locality, point_id, connector_type, slot_start, status,
                           session_id, start_time, end_time, energy_kwh
                    FROM v_reservation_details
                """
                params: tuple = ()
                if selected_status:
                    query += " WHERE status = %s"
                    params = (selected_status,)
                query += " ORDER BY slot_start DESC, reservation_id DESC;"

                cur.execute(query, params)
                reservations = [
                    {
                        "reservation_id": r[0],
                        "user_id": r[1],
                        "full_name": r[2],
                        "station_id": r[3],
                        "station_name": r[4],
                        "locality": r[5],
                        "point_id": r[6],
                        "connector_type": r[7],
                        "slot_start": r[8],
                        "status": r[9],
                        "session_id": r[10],
                        "start_time": r[11],
                        "end_time": r[12],
                        "energy_kwh": float(r[13]) if r[13] is not None else None,
                    }
                    for r in cur.fetchall()
                ]
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "reservations.html",
                reservations=[],
                statuses=RESERVATION_STATUSES,
                selected_status=selected_status,
                db_error=_safe_db_message(exc),
            ),
            503,
        )

    return render_template(
        "reservations.html",
        reservations=reservations,
        statuses=RESERVATION_STATUSES,
        selected_status=selected_status,
        db_error=None,
    )


@reservations_bp.route("/new", methods=["GET", "POST"])
def create_reservation():
    """Create a BOOKED reservation for an operational point and whole-hour slot."""
    form_data = {
        "user_id": request.values.get("user_id", ""),
        "point_id": request.values.get("point_id", ""),
        "slot_start": request.values.get("slot_start", ""),
    }

    try:
        users, points = _load_booking_options()
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "reservation_form.html",
                users=[],
                points=[],
                form_data=form_data,
                db_error=_safe_db_message(exc),
            ),
            503,
        )

    if request.method == "POST":
        user_id, e1 = parse_positive_int(form_data["user_id"], "EV user")
        point_id, e2 = parse_positive_int(form_data["point_id"], "Charging point")
        slot_start, e3 = parse_slot_start(form_data["slot_start"])
        errors = [e for e in (e1, e2, e3) if e]

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO reservations (user_id, point_id, slot_start, status)
                        VALUES (%s, %s, %s, %s)
                        RETURNING reservation_id;
                        """,
                        (user_id, point_id, slot_start, "BOOKED"),
                    )
                    reservation_id = cur.fetchone()[0]
        except psycopg.errors.UniqueViolation:
            flash(
                "Booking conflict: this charging point already has a reservation "
                "for the selected hourly slot.",
                "danger",
            )
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                409,
            )
        except psycopg.errors.RaiseException:
            flash(
                "This charging point is currently out of service and cannot be booked.",
                "danger",
            )
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )
        except psycopg.errors.ForeignKeyViolation:
            flash("Selected EV user or charging point does not exist.", "danger")
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )
        except psycopg.errors.CheckViolation:
            flash("Reservation slot must start exactly on the hour.", "danger")
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return (
                render_template(
                    "reservation_form.html",
                    users=users,
                    points=points,
                    form_data=form_data,
                    db_error=None,
                ),
                503,
            )

        flash(f"Reservation #{reservation_id} booked successfully.", "success")
        return redirect(url_for("reservations.list_reservations"))

    return render_template(
        "reservation_form.html",
        users=users,
        points=points,
        form_data=form_data,
        db_error=None,
    )


@reservations_bp.post("/<int:reservation_id>/cancel")
def cancel_reservation(reservation_id: int):
    """Cancel a BOOKED reservation, releasing the slot for re-booking."""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE reservations
                    SET status = %s
                    WHERE reservation_id = %s AND status = %s
                    RETURNING reservation_id;
                    """,
                    ("CANCELLED", reservation_id, "BOOKED"),
                )
                updated = cur.fetchone()
                if not updated:
                    cur.execute(
                        "SELECT status FROM reservations WHERE reservation_id = %s;",
                        (reservation_id,),
                    )
                    existing = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        flash(_safe_db_message(exc), "danger")
        return redirect(url_for("reservations.list_reservations")), 503

    if updated:
        flash(f"Reservation #{reservation_id} cancelled and slot released.", "success")
        return redirect(url_for("reservations.list_reservations"))

    if not existing:
        flash("Reservation not found.", "warning")
        return redirect(url_for("reservations.list_reservations")), 404

    flash("Only BOOKED reservations can be cancelled.", "warning")
    return redirect(url_for("reservations.list_reservations")), 400


@reservations_bp.route("/<int:reservation_id>/complete", methods=["GET", "POST"])
def complete_reservation(reservation_id: int):
    """Record a completed charging session and update reservation in one transaction."""
    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT reservation_id, full_name, station_name, locality,
                           point_id, connector_type, slot_start, status
                    FROM v_reservation_details
                    WHERE reservation_id = %s;
                    """,
                    (reservation_id,),
                )
                row = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "session_form.html",
                reservation=None,
                form_data={},
                db_error=_safe_db_message(exc),
            ),
            503,
        )

    if not row:
        flash("Reservation not found.", "warning")
        return redirect(url_for("reservations.list_reservations")), 404

    reservation = {
        "reservation_id": row[0],
        "full_name": row[1],
        "station_name": row[2],
        "locality": row[3],
        "point_id": row[4],
        "connector_type": row[5],
        "slot_start": row[6],
        "slot_end": row[6] + timedelta(hours=1),
        "status": row[7],
    }

    if reservation["status"] != "BOOKED":
        flash("Only BOOKED reservations can be completed with a charging session.", "warning")
        return redirect(url_for("reservations.list_reservations")), 400

    default_form = {
        "start_time": reservation["slot_start"].strftime("%Y-%m-%dT%H:%M"),
        "end_time": (reservation["slot_start"] + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M"),
        "energy_kwh": "",
    }

    if request.method == "POST":
        form_data = {
            "start_time": request.form.get("start_time", ""),
            "end_time": request.form.get("end_time", ""),
            "energy_kwh": request.form.get("energy_kwh", ""),
        }
        start_time, e1 = parse_datetime_local(form_data["start_time"], "Start time")
        end_time, e2 = parse_datetime_local(form_data["end_time"], "End time")
        energy_kwh, e3 = parse_positive_decimal(form_data["energy_kwh"], "Energy delivered (kWh)")
        errors = [e for e in (e1, e2, e3) if e]

        if start_time and end_time:
            errors.extend(validate_session_times(reservation["slot_start"], start_time, end_time))

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "session_form.html",
                    reservation=reservation,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )

        try:
            # Single transaction: update reservation status AND insert charging session.
            # Deferred constraint triggers validate consistency at commit.
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT slot_start, status
                        FROM reservations
                        WHERE reservation_id = %s
                        FOR UPDATE;
                        """,
                        (reservation_id,),
                    )
                    locked = cur.fetchone()
                    if not locked:
                        flash("Reservation not found.", "warning")
                        return redirect(url_for("reservations.list_reservations")), 404

                    locked_slot_start, locked_status = locked
                    if locked_status != "BOOKED":
                        flash("Only BOOKED reservations can be completed.", "warning")
                        return redirect(url_for("reservations.list_reservations")), 400

                    slot_errors = validate_session_times(locked_slot_start, start_time, end_time)
                    if slot_errors:
                        for err in slot_errors:
                            flash(err, "danger")
                        return (
                            render_template(
                                "session_form.html",
                                reservation=reservation,
                                form_data=form_data,
                                db_error=None,
                            ),
                            400,
                        )

                    cur.execute(
                        """
                        UPDATE reservations
                        SET status = %s
                        WHERE reservation_id = %s AND status = %s;
                        """,
                        ("COMPLETED", reservation_id, "BOOKED"),
                    )
                    cur.execute(
                        """
                        INSERT INTO charging_sessions
                            (reservation_id, start_time, end_time, energy_kwh)
                        VALUES (%s, %s, %s, %s);
                        """,
                        (reservation_id, start_time, end_time, energy_kwh),
                    )
        except (psycopg.errors.CheckViolation, psycopg.errors.RaiseException):
            flash(
                "Session data violates database constraints. "
                "Ensure times fit the reserved hour and energy is positive.",
                "danger",
            )
            return (
                render_template(
                    "session_form.html",
                    reservation=reservation,
                    form_data=form_data,
                    db_error=None,
                ),
                400,
            )
        except psycopg.errors.UniqueViolation:
            flash("A charging session has already been recorded for this reservation.", "danger")
            return (
                render_template(
                    "session_form.html",
                    reservation=reservation,
                    form_data=form_data,
                    db_error=None,
                ),
                409,
            )
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return (
                render_template(
                    "session_form.html",
                    reservation=reservation,
                    form_data=form_data,
                    db_error=None,
                ),
                503,
            )

        flash(
            f"Reservation #{reservation_id} completed and {energy_kwh} kWh session recorded.",
            "success",
        )
        return redirect(url_for("reservations.list_reservations"))

    return render_template(
        "session_form.html",
        reservation=reservation,
        form_data=default_form,
        db_error=None,
    )
