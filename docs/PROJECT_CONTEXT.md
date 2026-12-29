# Project Context

## Project Purpose & Scope
**Bengaluru Urban EV Charging Station Reservation & Energy Analytics System** is a local academic database application built for the MCA subject *Modern Database Management Systems (`26MCA1PCDB`)* at B.M.S. College of Engineering, Bengaluru.

It enables EV users to browse charging stations across Bengaluru Urban localities (such as Whitefield, Electronic City, Indiranagar, Jayanagar, Hebbal, and Marathahalli), inspect available hourly charging slots, make reservations, and cancel eligible bookings. Station operators can maintain station and charging point records, manage operational status, record completed charging sessions, and review energy and utilisation analytics.

### In Scope
- Local web application backed by PostgreSQL with simulated Bengaluru Urban data
- Full relational integrity enforced in PostgreSQL (keys, checks, partial unique index, triggers)
- Five essential functional modules (listed below)
- Execution and presentation of medium-to-complex analytical SQL queries (`Q01`–`Q12`)

### Out of Scope
- Online payment processing or billing gateways
- Live charger hardware / OCPP integration
- Route navigation or interactive maps
- Cloud hosting or production deployment
- Complex authentication/authorization infrastructure (unless explicitly approved later)

## Intended Users
- **EV Users** — Browse stations and charging points, view available hourly slots, reserve a point, and cancel `BOOKED` reservations.
- **Station Operators** — Manage stations and charging points, update operational availability, record completed charging sessions, and inspect booking status and energy delivery analytics.
- **Academic Evaluators** — Verify ER modelling, 3NF relational schema, PostgreSQL constraints/triggers, `Q01`–`Q12` analytical queries, and a clean, user-friendly UI.

## Approved Technology Stack
- **Operating System:** Fedora Linux 45 (WSL)
- **Database:** PostgreSQL running in Docker on `localhost:5432` (database: `ev_charging`)
- **Backend:** Python Flask
- **Database Driver:** Psycopg 3 (`psycopg[binary]`, with parameterised queries)
- **Frontend:** HTML, CSS, Bootstrap
- **Version Control:** Git + GitHub (`https://github.com/virupaxappamirji/bengaluru-ev-point-analytics-pg.git`)

## Five Essential Modules
1. **Dashboard** — High-level KPIs (station count, operational points, reservation status breakdown, total energy delivered) and quick navigation.
2. **Stations & Charging Points** — View stations by locality, view/manage charging points (`connector_type`, `power_kw`, `operational_status`), and list EV users supporting reservations.
3. **Reservations** — Check hourly slot availability for a point/date, create `BOOKED` reservations, view reservation listings with filters, and cancel eligible `BOOKED` reservations.
4. **Charging Sessions** — Record a charging session for a `BOOKED` reservation inside a single transaction (setting reservation status to `COMPLETED` and inserting the session within the reserved hour), and view completed sessions.
5. **Energy Analytics** — Run and display results from the approved database views (`v_reservation_details`, `v_station_daily_energy`) and analytical SQL queries (`Q01`–`Q12`).

## Approved Business Rules
Derived from the approved Phase 1–4 report (`report/Report.pdf`) and implemented in `sql/01_schema.sql`:

1. **Ownership & Cardinality**
   - Each charging point belongs to exactly one station (`1:M`).
   - Each reservation belongs to exactly one EV user (`1:M`) and one charging point (`1:M`).
   - Each completed reservation produces exactly one charging session (`1:1`).
2. **Time Slots & Timestamps**
   - Every reservation covers exactly one hour and must start on the hour (`slot_start = date_trunc('hour', slot_start)`).
   - Timestamps represent Bengaluru local time.
3. **Slot Exclusivity & Cancellation**
   - A charging point can have at most one non-cancelled reservation (`BOOKED` or `COMPLETED`) for a given `slot_start`.
   - Cancelling a reservation (`status = 'CANCELLED'`) releases the slot so it can be booked again.
4. **Point Availability**
   - Only `OPERATIONAL` charging points can be booked (`BOOKED`).
   - `OUT_OF_SERVICE` points are rejected by the `booking_point_check` trigger (using `FOR SHARE` locking to prevent concurrent status changes).
5. **Allowed Status & Enum Values**
   - Connector types: `CCS2`, `TYPE2`, `CHADEMO`
   - Charging point operational statuses: `OPERATIONAL`, `OUT_OF_SERVICE`
   - Reservation statuses: `BOOKED`, `COMPLETED`, `CANCELLED`
6. **Reservation–Session Consistency**
   - A `COMPLETED` reservation must have exactly one matching row in `charging_sessions`.
   - A `BOOKED` or `CANCELLED` reservation must have no row in `charging_sessions`.
   - Status update and session insert must happen in the **same transaction**; deferred constraint triggers validate consistency at commit.
   - A charging session must fit entirely within its reserved hour (`start_time >= slot_start` and `end_time <= slot_start + INTERVAL '1 hour'`).
7. **Value Validity & Deletion Protection**
   - `power_kw > 0`, `energy_kwh > 0`, and `end_time > start_time`.
   - Required text fields cannot be empty/whitespace-only; `email` is unique and must be lowercase and trimmed.
   - All foreign keys use `ON DELETE RESTRICT` to preserve linked records.
8. **Analytics Basis**
   - Energy summaries, reservation status counts, and utilisation metrics are computed directly from database records.
   - Note: `Q09` defines slot utilisation as a proxy using completed slots divided by `points * 5 * 24` over the 5-day window (`2026-12-15` to `2026-12-20`).
