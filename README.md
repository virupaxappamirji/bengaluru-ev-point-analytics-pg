# Bengaluru Urban EV Charging Station Reservation & Energy Analytics System

## Overview

A local web application for managing EV charging stations across Bengaluru Urban, reserving hourly charging slots, recording completed charging sessions transactionally, and analysing energy consumption and station utilisation using PostgreSQL.

## Features

- **Dashboard:** Displays live summary metrics from PostgreSQL, including total stations, total and operational charging points, total energy delivered (kWh), and reservation counts by status.
- **Charging Station Browsing and Management:** Lists stations with locality filtering and operational point counts. Station details show charging points and 24-hour slot availability for a selected date. Supports adding/editing stations and charging points and toggling point operational status (`OPERATIONAL` / `OUT_OF_SERVICE`) while preserving reservation history.
- **Slot Reservations and Cancellation:** Allows selecting a demo EV user, an operational charging point, and an exact-hour slot. Prevents duplicate active bookings (`uq_reservation_slot`) and blocks out-of-service points (`booking_point_check`) via PostgreSQL constraints and triggers. Supports cancelling `BOOKED` reservations to release the slot.
- **Charging Session Recording:** Completes a `BOOKED` reservation by updating its status to `COMPLETED` and inserting the matching charging session (`start_time`, `end_time`, `energy_kwh`) inside a single database transaction validated by deferred constraint triggers.
- **Energy Analytics:** Displays total energy delivered, completed sessions, reservation status breakdown, energy consumption by station (`Q03` pattern), daily energy consumption (`Q04` pattern), and station utilisation (`Q09` pattern) with optional start/end date filters.

## Tech Stack

- **Backend:** Python, Flask
- **Database:** PostgreSQL
- **Database Driver:** Psycopg 3 (`psycopg[binary]`)
- **Configuration:** `python-dotenv`
- **Frontend:** HTML, CSS, local Bootstrap 5.3.3 assets (`app/static/vendor/bootstrap/`, works offline)

## Project Structure

```text
.
├── app/
│   ├── __init__.py             # Flask app factory, /, and /health routes
│   ├── db.py                   # Psycopg 3 connection helper and .env loader
│   ├── routes_stations.py      # Stations, charging points, and operator routes
│   ├── routes_reservations.py  # Reservations, cancellation, and session completion
│   ├── routes_analytics.py     # Energy analytics route and utilisation calculation
│   ├── validators.py           # Input validation helpers
│   ├── static/
│   │   ├── css/style.css       # Custom stylesheet
│   │   └── vendor/bootstrap/   # Local Bootstrap 5.3.3 CSS and JS bundle
│   └── templates/              # Jinja2 HTML templates
├── design/                     # Chen ER diagram (chen_er.svg) and generator script
├── docs/                       # Context, schema summary, implementation plan, status
├── scripts/
│   ├── check_db.py             # Read-only DB connectivity, row counts, and views check
│   └── check_stage5.py         # Rollback-only live integration verification script
├── sql/                        # Ordered PostgreSQL setup, schema, data, views, queries
├── tests/                      # Automated unittest suite
├── .env.example                # Placeholder environment configuration template
├── requirements.txt            # Python dependencies
└── run.py                      # Local Flask development server entry point
```

## Prerequisites

- Python 3
- PostgreSQL (accessible on `localhost:5432`, e.g., via Docker)
- `psql` client (only needed when initializing a fresh database or running SQL scripts directly)

## Installation

```bash
git clone https://github.com/virupaxappamirji/bengaluru-ev-point-analytics-pg.git
cd bengaluru-ev-point-analytics-pg

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

## Configuration

The application reads database settings from environment variables via `app/db.py`. A local `.env` file in the project root is loaded automatically using `python-dotenv` without overriding already-exported shell environment variables.

```bash
cp .env.example .env
```

Edit `.env` with your local PostgreSQL settings (do not commit `.env`; it is listed in `.gitignore`):

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=ev_charging
PGUSER=your_db_user
PGPASSWORD=your_db_password
```

Both the Flask application and the scripts in `scripts/` share this configuration.

## Database Setup

### Fresh database

Run the SQL scripts once, in order, against a fresh PostgreSQL instance:

```bash
psql -U postgres -d postgres -f sql/00_create_database.sql
psql -U postgres -d ev_charging -f sql/01_schema.sql
psql -U postgres -d ev_charging -f sql/02_sample_data.sql
psql -U postgres -d ev_charging -f sql/03_indexes.sql
psql -U postgres -d ev_charging -f sql/04_validation.sql
psql -U postgres -d ev_charging -f sql/05_analytics_views.sql
```

- `sql/06_analytics_queries.sql` runs the 12 read-only analytics queries (`Q01`–`Q12`).
- `sql/07_query_guide.md` documents each query and its expected sample output.

### Existing database

If `ev_charging` is already initialized with the schema, sample data, and analytics views, skip `00_create_database.sql` through `05_analytics_views.sql`. Do not re-run `01_schema.sql` or `02_sample_data.sql` against a populated database.

## Usage

With the virtual environment activated and `.env` (or `PG*` environment variables) configured:

```bash
python run.py
```

The application starts at:

```text
http://127.0.0.1:5000
```

## Routes

| Route | Methods | Purpose |
|---|---|---|
| `/` | `GET` | Dashboard with live PostgreSQL summary metrics |
| `/health` | `GET` | JSON application and database connectivity status |
| `/stations/` | `GET` | List stations with optional `locality` filter |
| `/stations/<int:station_id>` | `GET` | Station details, charging points, and 24-hour slot availability (`date` filter) |
| `/stations/new` | `GET`, `POST` | Add a charging station |
| `/stations/<int:station_id>/edit` | `GET`, `POST` | Edit an existing station |
| `/stations/<int:station_id>/points/new` | `GET`, `POST` | Add a charging point to a station |
| `/stations/<int:station_id>/points/<int:point_id>/edit` | `GET`, `POST` | Edit an existing charging point |
| `/stations/<int:station_id>/points/<int:point_id>/status` | `POST` | Change a charging point's operational status |
| `/reservations/` | `GET` | List reservations with optional `status` filter |
| `/reservations/new` | `GET`, `POST` | Reserve an hourly slot for an operational charging point |
| `/reservations/<int:reservation_id>/cancel` | `POST` | Cancel a `BOOKED` reservation and release the slot |
| `/reservations/<int:reservation_id>/complete` | `GET`, `POST` | Complete a reservation and record its charging session in one transaction |
| `/analytics` | `GET` | Energy analytics and station utilisation (`start_date`, `end_date` filters) |

## Testing

### Automated unit tests

Runs with Python's built-in `unittest` using mocked database connections (no live database required):

```bash
python -m unittest discover -s tests -v
```

### Live database checks

With PostgreSQL running and `.env` or `PG*` environment variables configured:

```bash
# Read-only check: database name, version, table row counts, and analytics views
python scripts/check_db.py

# Rollback-only integration check: Flask pages, operator CRUD, booking conflicts,
# cancellation, session recording, deferred triggers, and row-count persistence
python scripts/check_stage5.py

# Read-only execution of all 12 analytics queries (Q01–Q12)
psql -v ON_ERROR_STOP=1 -f sql/06_analytics_queries.sql
```
