"""Stations, charging points, and basic operator management routes."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
import psycopg

from app.db import DatabaseConfigError, get_connection
from app.validators import (
    CONNECTOR_TYPES,
    OPERATIONAL_STATUSES,
    parse_choice,
    parse_date,
    parse_positive_decimal,
    parse_required_text,
)

stations_bp = Blueprint("stations", __name__, url_prefix="/stations")


def _safe_db_message(exc: Exception) -> str:
    """Return a sanitized user-friendly database error message."""
    if isinstance(exc, DatabaseConfigError):
        return str(exc)
    return f"Database error ({type(exc).__name__})."


def _build_daily_slots(selected_date: date, points: list[dict], booked_map: dict) -> list[dict]:
    """Build 24 hourly slot rows for each charging point on the chosen date."""
    point_slots = []
    for point in points:
        hours = []
        for hour in range(24):
            slot_dt = datetime(
                selected_date.year, selected_date.month, selected_date.day, hour, 0
            )
            existing_status = booked_map.get((point["point_id"], slot_dt))
            if existing_status:
                state = existing_status
                available = False
            elif point["operational_status"] != "OPERATIONAL":
                state = "OUT_OF_SERVICE"
                available = False
            else:
                state = "AVAILABLE"
                available = True
            hours.append(
                {
                    "label": f"{hour:02d}:00",
                    "slot_param": slot_dt.strftime("%Y-%m-%dT%H:%M"),
                    "state": state,
                    "available": available,
                }
            )
        point_slots.append({"point": point, "hours": hours})
    return point_slots


@stations_bp.get("/")
def list_stations():
    """List stations from PostgreSQL with optional locality filter."""
    selected_locality = (request.args.get("locality") or "").strip()
    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT DISTINCT locality FROM stations ORDER BY locality;")
                localities = [row[0] for row in cur.fetchall()]

                base_sql = """
                    SELECT
                        s.station_id,
                        s.name,
                        s.locality,
                        s.address,
                        COUNT(p.point_id) AS total_points,
                        COALESCE(SUM(CASE WHEN p.operational_status = %s THEN 1 ELSE 0 END), 0)
                            AS operational_points
                    FROM stations s
                    LEFT JOIN charging_points p ON p.station_id = s.station_id
                """
                params: list = ["OPERATIONAL"]
                if selected_locality:
                    base_sql += " WHERE s.locality = %s"
                    params.append(selected_locality)
                base_sql += " GROUP BY s.station_id, s.name, s.locality, s.address ORDER BY s.station_id;"

                cur.execute(base_sql, tuple(params))
                stations = [
                    {
                        "station_id": r[0],
                        "name": r[1],
                        "locality": r[2],
                        "address": r[3],
                        "total_points": int(r[4]),
                        "operational_points": int(r[5]),
                    }
                    for r in cur.fetchall()
                ]
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "stations.html",
                stations=[],
                localities=[],
                selected_locality=selected_locality,
                db_error=_safe_db_message(exc),
            ),
            503,
        )

    return render_template(
        "stations.html",
        stations=stations,
        localities=localities,
        selected_locality=selected_locality,
        db_error=None,
    )


@stations_bp.get("/<int:station_id>")
def station_detail(station_id: int):
    """Display station info, charging points, and hourly slot availability."""
    selected_date, date_error = parse_date(request.args.get("date"), default=date.today())
    if date_error:
        flash(date_error, "warning")
        selected_date = date.today()

    day_start = datetime(selected_date.year, selected_date.month, selected_date.day, 0, 0)
    day_end = day_start + timedelta(days=1)

    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT station_id, name, locality, address FROM stations WHERE station_id = %s;",
                    (station_id,),
                )
                station_row = cur.fetchone()
                if not station_row:
                    flash("Station not found.", "warning")
                    return redirect(url_for("stations.list_stations")), 404

                station = {
                    "station_id": station_row[0],
                    "name": station_row[1],
                    "locality": station_row[2],
                    "address": station_row[3],
                }

                cur.execute(
                    """
                    SELECT point_id, station_id, connector_type, power_kw, operational_status
                    FROM charging_points
                    WHERE station_id = %s
                    ORDER BY point_id;
                    """,
                    (station_id,),
                )
                points = [
                    {
                        "point_id": r[0],
                        "station_id": r[1],
                        "connector_type": r[2],
                        "power_kw": float(r[3]),
                        "operational_status": r[4],
                    }
                    for r in cur.fetchall()
                ]

                booked_map: dict[tuple[int, datetime], str] = {}
                if points:
                    cur.execute(
                        """
                        SELECT r.point_id, r.slot_start, r.status
                        FROM reservations r
                        JOIN charging_points p ON p.point_id = r.point_id
                        WHERE p.station_id = %s
                          AND r.status <> %s
                          AND r.slot_start >= %s
                          AND r.slot_start < %s;
                        """,
                        (station_id, "CANCELLED", day_start, day_end),
                    )
                    for point_id, slot_start, status in cur.fetchall():
                        booked_map[(point_id, slot_start)] = status
    except (DatabaseConfigError, psycopg.Error) as exc:
        return (
            render_template(
                "station_detail.html",
                station=None,
                points=[],
                point_slots=[],
                selected_date=selected_date.isoformat(),
                db_error=_safe_db_message(exc),
            ),
            503,
        )

    point_slots = _build_daily_slots(selected_date, points, booked_map)
    return render_template(
        "station_detail.html",
        station=station,
        points=points,
        point_slots=point_slots,
        selected_date=selected_date.isoformat(),
        db_error=None,
    )


@stations_bp.route("/new", methods=["GET", "POST"])
def create_station():
    """Add a new charging station."""
    form_data = {"name": "", "locality": "", "address": ""}
    if request.method == "POST":
        form_data = {
            "name": request.form.get("name", ""),
            "locality": request.form.get("locality", ""),
            "address": request.form.get("address", ""),
        }
        name, e1 = parse_required_text(form_data["name"], "Station name", 100)
        locality, e2 = parse_required_text(form_data["locality"], "Locality", 80)
        address, e3 = parse_required_text(form_data["address"], "Address")
        errors = [e for e in (e1, e2, e3) if e]

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("station_form.html", station=None, form_data=form_data), 400

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO stations (name, locality, address)
                        VALUES (%s, %s, %s)
                        RETURNING station_id;
                        """,
                        (name, locality, address),
                    )
                    new_id = cur.fetchone()[0]
        except psycopg.errors.CheckViolation:
            flash("Station details failed database validation.", "danger")
            return render_template("station_form.html", station=None, form_data=form_data), 400
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return render_template("station_form.html", station=None, form_data=form_data), 503

        flash("Station added successfully.", "success")
        return redirect(url_for("stations.station_detail", station_id=new_id))

    return render_template("station_form.html", station=None, form_data=form_data)


@stations_bp.route("/<int:station_id>/edit", methods=["GET", "POST"])
def edit_station(station_id: int):
    """Edit an existing station's details."""
    if request.method == "POST":
        form_data = {
            "name": request.form.get("name", ""),
            "locality": request.form.get("locality", ""),
            "address": request.form.get("address", ""),
        }
        name, e1 = parse_required_text(form_data["name"], "Station name", 100)
        locality, e2 = parse_required_text(form_data["locality"], "Locality", 80)
        address, e3 = parse_required_text(form_data["address"], "Address")
        errors = [e for e in (e1, e2, e3) if e]
        station_stub = {"station_id": station_id}

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template("station_form.html", station=station_stub, form_data=form_data),
                400,
            )

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE stations
                        SET name = %s, locality = %s, address = %s
                        WHERE station_id = %s
                        RETURNING station_id;
                        """,
                        (name, locality, address, station_id),
                    )
                    updated = cur.fetchone()
        except psycopg.errors.CheckViolation:
            flash("Station details failed database validation.", "danger")
            return (
                render_template("station_form.html", station=station_stub, form_data=form_data),
                400,
            )
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return (
                render_template("station_form.html", station=station_stub, form_data=form_data),
                503,
            )

        if not updated:
            flash("Station not found.", "warning")
            return redirect(url_for("stations.list_stations")), 404

        flash("Station updated successfully.", "success")
        return redirect(url_for("stations.station_detail", station_id=station_id))

    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT station_id, name, locality, address FROM stations WHERE station_id = %s;",
                    (station_id,),
                )
                row = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        flash(_safe_db_message(exc), "danger")
        return render_template("station_form.html", station=None, form_data={}), 503

    if not row:
        flash("Station not found.", "warning")
        return redirect(url_for("stations.list_stations")), 404

    station = {"station_id": row[0], "name": row[1], "locality": row[2], "address": row[3]}
    return render_template("station_form.html", station=station, form_data=station)


@stations_bp.route("/<int:station_id>/points/new", methods=["GET", "POST"])
def create_point(station_id: int):
    """Add a new charging point to a station."""
    form_data = {"connector_type": "CCS2", "power_kw": "", "operational_status": "OPERATIONAL"}
    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT station_id, name FROM stations WHERE station_id = %s;",
                    (station_id,),
                )
                station_row = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        flash(_safe_db_message(exc), "danger")
        return (
            render_template(
                "point_form.html",
                station=None,
                point=None,
                form_data=form_data,
                connector_types=CONNECTOR_TYPES,
                operational_statuses=OPERATIONAL_STATUSES,
            ),
            503,
        )

    if not station_row:
        flash("Station not found.", "warning")
        return redirect(url_for("stations.list_stations")), 404

    station = {"station_id": station_row[0], "name": station_row[1]}

    if request.method == "POST":
        form_data = {
            "connector_type": request.form.get("connector_type", ""),
            "power_kw": request.form.get("power_kw", ""),
            "operational_status": request.form.get("operational_status", ""),
        }
        connector, e1 = parse_choice(form_data["connector_type"], CONNECTOR_TYPES, "Connector type")
        power_kw, e2 = parse_positive_decimal(
            form_data["power_kw"], "Power (kW)", max_value=Decimal("9999.99")
        )
        op_status, e3 = parse_choice(
            form_data["operational_status"], OPERATIONAL_STATUSES, "Operational status"
        )
        errors = [e for e in (e1, e2, e3) if e]
        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=None,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                400,
            )

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO charging_points
                            (station_id, connector_type, power_kw, operational_status)
                        VALUES (%s, %s, %s, %s);
                        """,
                        (station_id, connector, power_kw, op_status),
                    )
        except (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation):
            flash("Charging point values failed database validation.", "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=None,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                400,
            )
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=None,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                503,
            )

        flash("Charging point added successfully.", "success")
        return redirect(url_for("stations.station_detail", station_id=station_id))

    return render_template(
        "point_form.html",
        station=station,
        point=None,
        form_data=form_data,
        connector_types=CONNECTOR_TYPES,
        operational_statuses=OPERATIONAL_STATUSES,
    )


@stations_bp.route("/<int:station_id>/points/<int:point_id>/edit", methods=["GET", "POST"])
def edit_point(station_id: int, point_id: int):
    """Edit an existing charging point while preserving reservation history."""
    try:
        with get_connection(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT s.station_id, s.name, p.point_id, p.connector_type,
                           p.power_kw, p.operational_status
                    FROM charging_points p
                    JOIN stations s ON s.station_id = p.station_id
                    WHERE p.station_id = %s AND p.point_id = %s;
                    """,
                    (station_id, point_id),
                )
                row = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        flash(_safe_db_message(exc), "danger")
        return (
            render_template(
                "point_form.html",
                station=None,
                point=None,
                form_data={},
                connector_types=CONNECTOR_TYPES,
                operational_statuses=OPERATIONAL_STATUSES,
            ),
            503,
        )

    if not row:
        flash("Charging point not found.", "warning")
        return redirect(url_for("stations.station_detail", station_id=station_id)), 404

    station = {"station_id": row[0], "name": row[1]}
    point = {
        "point_id": row[2],
        "connector_type": row[3],
        "power_kw": str(row[4]),
        "operational_status": row[5],
    }

    if request.method == "POST":
        form_data = {
            "connector_type": request.form.get("connector_type", ""),
            "power_kw": request.form.get("power_kw", ""),
            "operational_status": request.form.get("operational_status", ""),
        }
        connector, e1 = parse_choice(form_data["connector_type"], CONNECTOR_TYPES, "Connector type")
        power_kw, e2 = parse_positive_decimal(
            form_data["power_kw"], "Power (kW)", max_value=Decimal("9999.99")
        )
        op_status, e3 = parse_choice(
            form_data["operational_status"], OPERATIONAL_STATUSES, "Operational status"
        )
        errors = [e for e in (e1, e2, e3) if e]
        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=point,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                400,
            )

        try:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE charging_points
                        SET connector_type = %s, power_kw = %s, operational_status = %s
                        WHERE point_id = %s AND station_id = %s
                        RETURNING point_id;
                        """,
                        (connector, power_kw, op_status, point_id, station_id),
                    )
                    updated = cur.fetchone()
        except psycopg.errors.CheckViolation:
            flash("Charging point values failed database validation.", "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=point,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                400,
            )
        except (DatabaseConfigError, psycopg.Error) as exc:
            flash(_safe_db_message(exc), "danger")
            return (
                render_template(
                    "point_form.html",
                    station=station,
                    point=point,
                    form_data=form_data,
                    connector_types=CONNECTOR_TYPES,
                    operational_statuses=OPERATIONAL_STATUSES,
                ),
                503,
            )

        if not updated:
            flash("Charging point not found.", "warning")
            return redirect(url_for("stations.station_detail", station_id=station_id)), 404

        flash("Charging point updated successfully.", "success")
        return redirect(url_for("stations.station_detail", station_id=station_id))

    return render_template(
        "point_form.html",
        station=station,
        point=point,
        form_data=point,
        connector_types=CONNECTOR_TYPES,
        operational_statuses=OPERATIONAL_STATUSES,
    )


@stations_bp.post("/<int:station_id>/points/<int:point_id>/status")
def update_point_status(station_id: int, point_id: int):
    """Toggle or set a charging point's operational status without losing history."""
    new_status, error = parse_choice(
        request.form.get("operational_status"), OPERATIONAL_STATUSES, "Operational status"
    )
    if error:
        flash(error, "danger")
        return redirect(url_for("stations.station_detail", station_id=station_id)), 400

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE charging_points
                    SET operational_status = %s
                    WHERE point_id = %s AND station_id = %s
                    RETURNING point_id;
                    """,
                    (new_status, point_id, station_id),
                )
                updated = cur.fetchone()
    except (DatabaseConfigError, psycopg.Error) as exc:
        flash(_safe_db_message(exc), "danger")
        return redirect(url_for("stations.station_detail", station_id=station_id)), 503

    if not updated:
        flash("Charging point not found.", "warning")
        return redirect(url_for("stations.station_detail", station_id=station_id)), 404

    flash(f"Point #{point_id} status changed to {new_status}.", "success")
    return redirect(url_for("stations.station_detail", station_id=station_id))
