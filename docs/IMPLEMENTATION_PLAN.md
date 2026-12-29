# Phase 6 Implementation Plan

Application implementation follows seven sequential stages. Stop for user review and approval after each stage.

## Stage Overview

| Stage | Title | Status | Depends On |
|---|---|---|---|
| Stage 1 | Workspace Preparation | **In Progress** | Phases 1–5 complete |
| Stage 2 | Environment, PostgreSQL Verification & Flask Skeleton | Pending | Stage 1 approved |
| Stage 3 | Stations, Charging Points & EV Users Module | Pending | Stage 2 approved |
| Stage 4 | Reservations Module (Availability, Booking & Cancellation) | Pending | Stage 3 approved |
| Stage 5 | Charging Sessions Module (Transactional Completion) | Pending | Stage 4 approved |
| Stage 6 | Dashboard & Energy Analytics Module | Pending | Stage 5 approved |
| Stage 7 | Testing, UI Polish & Final Documentation | Pending | Stage 6 approved |

---

## Stage 1 — Workspace Preparation *(In Progress)*
- **Goal:** Inspect existing assets and Git state, prepare project directories, document persistent rules and context, configure `.gitignore`, and add root `README.md`. No database connection, no dependency installs, no application code, no commits/pushes.
- **Dependencies:** Approved Phases 1–5 files in `sql/`, `design/`, `report/`, and `sources/`.
- **Acceptance Criteria:**
  - All existing files in `sql/`, `design/`, `report/`, and `sources/` remain unchanged.
  - Directories `app/templates/`, `app/static/css/`, `docs/`, and `tests/` exist without placeholder code.
  - `AGENTS.md`, `docs/PROJECT_CONTEXT.md`, `docs/DATABASE_SCHEMA.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/STATUS.md`, `.gitignore`, and `README.md` exist and accurately match `sql/01_schema.sql`.
  - Git status, branch, and remote are inspected and reported with no commits or pushes made.
  - `.gitignore` excludes `.env`, local env files, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, editor/OS temp files, and logs, while allowing `.env.example`.

## Stage 2 — Environment, PostgreSQL Verification & Flask Skeleton *(Pending)*
- **Goal:** Set up Python virtual environment and dependencies (`Flask`, `psycopg[binary]`, `python-dotenv`, `pytest` as needed), create `.env.example` (no real secrets), verify PostgreSQL Docker connectivity and confirm Phase 4–5 scripts/views/queries execute cleanly on PostgreSQL, and build the minimal Flask app skeleton with base Bootstrap layout and DB helper.
- **Dependencies:** Stage 1 approved; PostgreSQL Docker container accessible on `localhost:5432` with `ev_charging`.
- **Acceptance Criteria:**
  - `requirements.txt` and `.env.example` created; `.env` ignored by Git.
  - PostgreSQL validation (`sql/04_validation.sql`) and views/queries (`sql/05_analytics_views.sql`, `sql/06_analytics_queries.sql`) verified against live PostgreSQL.
  - Minimal Flask app factory/entrypoint starts cleanly, loads DB config from environment variables, has a `/health` or DB connectivity check, and renders a base Bootstrap template with navigation for the five modules.
  - No hardcoded credentials or application data.

## Stage 3 — Stations, Charging Points & EV Users Module *(Pending)*
- **Goal:** Implement viewing and basic operator management for stations and charging points, plus EV user listing/lookup to support booking.
- **Dependencies:** Stage 2 approved.
- **Acceptance Criteria:**
  - Browse stations with locality filter and operational vs. total point counts.
  - Add/edit stations and charging points (respecting `connector_type`, `power_kw > 0`, `operational_status` constraints) using parameterised SQL.
  - Toggle charging point status (`OPERATIONAL` / `OUT_OF_SERVICE`) cleanly.
  - List/create EV users with normalized lowercase trimmed email and friendly duplicate-email error handling.
  - Safe deletion handling respecting `ON DELETE RESTRICT`.

## Stage 4 — Reservations Module *(Pending)*
- **Goal:** Implement hourly slot availability browsing, booking creation, reservation listing/filtering, and cancellation.
- **Dependencies:** Stage 3 approved.
- **Acceptance Criteria:**
  - Show available vs. reserved hourly slots for a chosen station/point and date (Bengaluru local time).
  - Create `BOOKED` reservations with whole-hour validation and user/point selection.
  - Gracefully surface PostgreSQL errors for double-booking (`uq_reservation_slot`) and `OUT_OF_SERVICE` points (`booking_point_check`).
  - Cancel eligible `BOOKED` reservations (releasing the slot for re-booking) and prevent cancelling `COMPLETED` reservations.
  - Filter reservations by status, station, user, and date.

## Stage 5 — Charging Sessions Module *(Pending)*
- **Goal:** Implement transactional completion of `BOOKED` reservations into `COMPLETED` reservations with their corresponding charging session, plus session history browsing.
- **Dependencies:** Stage 4 approved.
- **Acceptance Criteria:**
  - Update `reservations.status = 'COMPLETED'` and insert into `charging_sessions` in a **single database transaction** (`COMMIT` together or `ROLLBACK` on error).
  - Validate and surface clear messages for session time bounds (within `[slot_start, slot_start + 1 hour]`, `end_time > start_time`) and `energy_kwh > 0`.
  - Demonstrate that deferred triggers (`reservation_session_consistency` / `session_reservation_consistency`) prevent inconsistent state.
  - List completed charging sessions with station, point, user, duration, and `energy_kwh`.

## Stage 6 — Dashboard & Energy Analytics Module *(Pending)*
- **Goal:** Build the Dashboard overview and Energy Analytics pages powered directly by `v_reservation_details`, `v_station_daily_energy`, and all 12 queries (`Q01`–`Q12`).
- **Dependencies:** Stage 5 approved.
- **Acceptance Criteria:**
  - Dashboard shows live DB-driven KPIs (total stations, operational points, reservation status counts, total energy delivered) and recent/upcoming bookings.
  - Analytics page exposes `Q01`–`Q12` with clear titles, SQL explanations, clean Bootstrap tables, and optional date/station filters where appropriate.
  - Simple charts or visual summaries (if kept lightweight and beginner-friendly) render strictly from DB data.
  - Zero hardcoded numbers or mock rows.

## Stage 7 — Testing, UI Polish & Final Documentation *(Pending)*
- **Goal:** Write automated tests for key routes, constraints, and transactional behaviour; refine Bootstrap UI usability/responsiveness; and update final documentation (`README.md`, `docs/STATUS.md`, run guide) for MCA viva/report demonstration.
- **Dependencies:** Stage 6 approved.
- **Acceptance Criteria:**
  - Automated tests in `tests/` pass (covering validation, parameterised CRUD, duplicate booking prevention, `OUT_OF_SERVICE` rejection, cancellation slot release, transactional completion + rollback, and analytics queries).
  - Clean, consistent, responsive Bootstrap UI across all five modules with clear flash messages and error pages.
  - Final documentation explains setup on Fedora WSL + Docker PostgreSQL, running tests, demo workflow, and screenshot checklist for the AAT report.
