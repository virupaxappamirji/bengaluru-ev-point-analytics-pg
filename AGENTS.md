# Project Instructions — AGENTS.md

## Project
**Bengaluru Urban EV Charging Station Reservation & Energy Analytics System**
MCA DBMS Project (`26MCA1PCDB` — Modern Database Management Systems, BMSCE).

## Approved Technology Stack
- **Operating Environment:** Fedora Linux 45 (WSL)
- **Database:** PostgreSQL running in Docker on `localhost:5432`, database name `ev_charging`
- **Backend:** Python Flask
- **Database Driver:** Psycopg 3 (`psycopg[binary]`)
- **Frontend:** HTML, CSS, Bootstrap
- **Version Control:** Git (GitHub `origin`: `https://github.com/virupaxappamirji/bengaluru-ev-point-analytics-pg.git`, branch `main`)

## Project Scope & Five Essential Modules
Local academic database application using simulated Bengaluru Urban EV charging data. Out of scope: online payments, live charger hardware integration, navigation/maps, and cloud hosting.

Five essential modules:
1. **Dashboard** — Summary metrics (stations, operational points, reservations by status, total energy delivered) sourced directly from PostgreSQL.
2. **Stations & Charging Points** — Browse and manage stations and charging points, including connector type, power (`kW`), and operational status (`OPERATIONAL`, `OUT_OF_SERVICE`).
3. **Reservations** — View hourly slot availability, create bookings (with EV user selection), and cancel eligible `BOOKED` reservations.
4. **Charging Sessions** — Complete a `BOOKED` reservation by updating status to `COMPLETED` and inserting its matching charging session inside a single database transaction.
5. **Energy Analytics** — Present insights from the approved views (`v_reservation_details`, `v_station_daily_energy`) and analytics queries (`Q01`–`Q12`).

*(EV user listing/lookup supports Reservations; no full authentication/payment system is required unless explicitly approved.)*

## Approved Database Schema (Do Not Redesign)
Phases 1–5 are approved and complete. Do **not** alter tables, columns, keys, constraints, indexes, triggers, views, or sample data without explicit user approval.

Approved tables (see `docs/DATABASE_SCHEMA.md` and `sql/01_schema.sql`):
- `ev_users` (`user_id` PK, `full_name`, `email` UNIQUE)
- `stations` (`station_id` PK, `name`, `locality`, `address`)
- `charging_points` (`point_id` PK, `station_id` FK, `connector_type`, `power_kw`, `operational_status`)
- `reservations` (`reservation_id` PK, `user_id` FK, `point_id` FK, `slot_start`, `status`)
- `charging_sessions` (`session_id` PK, `reservation_id` FK UNIQUE, `start_time`, `end_time`, `energy_kwh`)

Approved views (see `sql/05_analytics_views.sql`):
- `v_reservation_details`
- `v_station_daily_energy`

Approved integrity mechanisms:
- Partial unique index `uq_reservation_slot` on `reservations (point_id, slot_start) WHERE status <> 'CANCELLED'`
- `BEFORE` triggers: `booking_point_check`, `session_parent_lock`
- Deferred constraint triggers: `reservation_session_consistency`, `session_reservation_consistency`

## Mandatory Engineering Rules
1. **No database redesign without approval.** Reuse the existing schema, views, constraints, and triggers in PostgreSQL.
2. **Parameterised SQL only.** Every application query with user input must use Psycopg 3 parameter placeholders (`%s`). Never build SQL strings with interpolation or concatenation of user input.
3. **Environment-based credentials.** Load database host, port, database name, user, and password from environment variables (e.g., `.env` loaded locally, documented via `.env.example` with placeholders only).
4. **No secrets in source code or Git.** Never hardcode passwords, commit `.env`, or print credentials in logs or responses.
5. **No hardcoded application data.** All stations, points, users, reservations, sessions, KPIs, and analytics must come from PostgreSQL queries.
6. **Simple, beginner-friendly Flask architecture.** Keep modules, templates, routes, and database helpers easy to read, explain, and demonstrate for an MCA viva. Avoid unnecessary ORMs, heavy frameworks, or over-engineering.
7. **Transactional correctness.** When completing a reservation, update `reservations.status = 'COMPLETED'` and insert into `charging_sessions` in the **same transaction**, handling PostgreSQL constraint/trigger exceptions cleanly with rollback and user-friendly messages.
8. **Preserve existing SQL and reference materials.** Treat `sql/`, `design/`, `report/`, and `sources/` as read-only reference assets. Do not rename, move, delete, or overwrite them.
9. **One implementation stage at a time.** Follow `docs/IMPLEMENTATION_PLAN.md` strictly. Do not jump ahead to future stages.
10. **Verify before claiming completion.** Run real checks relevant to each stage and clearly distinguish verified vs. unverified outcomes in `docs/STATUS.md` and responses.
11. **Stop after each stage for approval.** Present results, verification status, and any blockers, then wait for explicit approval before proceeding to the next stage.
