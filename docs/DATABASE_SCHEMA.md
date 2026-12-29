# Database Schema Summary

> Source of truth: [01_schema.sql](file:///home/vmm/Academics/dbms/aat/bengaluru-ev-point-analytics-pg/sql/01_schema.sql), [03_indexes.sql](file:///home/vmm/Academics/dbms/aat/bengaluru-ev-point-analytics-pg/sql/03_indexes.sql), [05_analytics_views.sql](file:///home/vmm/Academics/dbms/aat/bengaluru-ev-point-analytics-pg/sql/05_analytics_views.sql), and [02_sample_data.sql](file:///home/vmm/Academics/dbms/aat/bengaluru-ev-point-analytics-pg/sql/02_sample_data.sql).
>
> **No changes were made to any SQL file in Phase 6, Stage 1.**

- **Database:** `ev_charging` (created by `sql/00_create_database.sql`)
- **Normalization:** 3NF (documented in `report/Report.pdf`)
- **ER Diagram:** [chen_er.svg](file:///home/vmm/Academics/dbms/aat/bengaluru-ev-point-analytics-pg/design/chen_er.svg)

---

## Tables

### 1. `ev_users`
Stores registered EV users.

| Column | Type | Constraints |
|---|---|---|
| `user_id` | `INTEGER` | `GENERATED ALWAYS AS IDENTITY`, `PRIMARY KEY` |
| `full_name` | `VARCHAR(100)` | `NOT NULL`, `CHECK (btrim(full_name) <> '')` |
| `email` | `VARCHAR(254)` | `NOT NULL`, `UNIQUE`, `CHECK (email = lower(btrim(email)) AND email <> '')` |

### 2. `stations`
Stores EV charging stations in Bengaluru Urban.

| Column | Type | Constraints |
|---|---|---|
| `station_id` | `INTEGER` | `GENERATED ALWAYS AS IDENTITY`, `PRIMARY KEY` |
| `name` | `VARCHAR(100)` | `NOT NULL`, `CHECK (btrim(name) <> '')` |
| `locality` | `VARCHAR(80)` | `NOT NULL`, `CHECK (btrim(locality) <> '')` |
| `address` | `TEXT` | `NOT NULL`, `CHECK (btrim(address) <> '')` |

### 3. `charging_points`
Stores individual charging points belonging to a station.

| Column | Type | Constraints |
|---|---|---|
| `point_id` | `INTEGER` | `GENERATED ALWAYS AS IDENTITY`, `PRIMARY KEY` |
| `station_id` | `INTEGER` | `NOT NULL`, `REFERENCES stations(station_id) ON DELETE RESTRICT` |
| `connector_type` | `VARCHAR(20)` | `NOT NULL`, `CHECK (connector_type IN ('CCS2', 'TYPE2', 'CHADEMO'))` |
| `power_kw` | `NUMERIC(6,2)` | `NOT NULL`, `CHECK (power_kw > 0)` |
| `operational_status` | `VARCHAR(20)` | `NOT NULL`, `DEFAULT 'OPERATIONAL'`, `CHECK (operational_status IN ('OPERATIONAL', 'OUT_OF_SERVICE'))` |

### 4. `reservations`
Stores one-hour charging slot reservations.

| Column | Type | Constraints |
|---|---|---|
| `reservation_id` | `INTEGER` | `GENERATED ALWAYS AS IDENTITY`, `PRIMARY KEY` |
| `user_id` | `INTEGER` | `NOT NULL`, `REFERENCES ev_users(user_id) ON DELETE RESTRICT` |
| `point_id` | `INTEGER` | `NOT NULL`, `REFERENCES charging_points(point_id) ON DELETE RESTRICT` |
| `slot_start` | `TIMESTAMP` | `NOT NULL`, `CHECK (slot_start = date_trunc('hour', slot_start))` |
| `status` | `VARCHAR(12)` | `NOT NULL`, `DEFAULT 'BOOKED'`, `CHECK (status IN ('BOOKED', 'COMPLETED', 'CANCELLED'))` |

### 5. `charging_sessions`
Stores actual energy delivery sessions for completed reservations.

| Column | Type | Constraints |
|---|---|---|
| `session_id` | `INTEGER` | `GENERATED ALWAYS AS IDENTITY`, `PRIMARY KEY` |
| `reservation_id` | `INTEGER` | `NOT NULL`, `UNIQUE`, `REFERENCES reservations(reservation_id) ON DELETE RESTRICT` |
| `start_time` | `TIMESTAMP` | `NOT NULL` |
| `end_time` | `TIMESTAMP` | `NOT NULL`, `CHECK (end_time > start_time)` |
| `energy_kwh` | `NUMERIC(8,2)` | `NOT NULL`, `CHECK (energy_kwh > 0)` |

---

## Relationships

| Relationship (Chen ER) | Cardinality | Foreign Key | Participation & Delete Rule |
|---|---|---|---|
| `Station` — *Contains* — `ChargingPoint` | 1 : M | `charging_points.station_id -> stations.station_id` | Total on `ChargingPoint`; `ON DELETE RESTRICT` |
| `EVUser` — *Makes* — `Reservation` | 1 : M | `reservations.user_id -> ev_users.user_id` | Total on `Reservation`; `ON DELETE RESTRICT` |
| `ChargingPoint` — *Assigned to* — `Reservation` | 1 : M | `reservations.point_id -> charging_points.point_id` | Total on `Reservation`; `ON DELETE RESTRICT` |
| `Reservation` — *Produces* — `ChargingSession` | 1 : 1 | `charging_sessions.reservation_id -> reservations.reservation_id` (UNIQUE) | Total on `ChargingSession`; `ON DELETE RESTRICT` |

---

## Allowed Status & Domain Values

| Column | Allowed Values | Default |
|---|---|---|
| `charging_points.connector_type` | `CCS2`, `TYPE2`, `CHADEMO` | *(none)* |
| `charging_points.operational_status` | `OPERATIONAL`, `OUT_OF_SERVICE` | `'OPERATIONAL'` |
| `reservations.status` | `BOOKED`, `COMPLETED`, `CANCELLED` | `'BOOKED'` |

---

## Indexes

From `sql/01_schema.sql`:
- `uq_reservation_slot` — **Partial unique index** on `reservations (point_id, slot_start) WHERE status <> 'CANCELLED'` (ensures completed and booked reservations retain a slot while cancelled reservations release it).
- Built-in unique/primary-key indexes including `ev_users(email)` and `charging_sessions(reservation_id)`.

From `sql/03_indexes.sql`:
- `idx_points_station` on `charging_points(station_id)`
- `idx_reservations_user_slot` on `reservations(user_id, slot_start)`
- `idx_reservations_slot` on `reservations(slot_start)`

---

## Triggers & Trigger Functions

Defined in `sql/01_schema.sql`:

| Trigger | Timing / Event | Table | Function | Purpose |
|---|---|---|---|---|
| `booking_point_check` | `BEFORE INSERT OR UPDATE` | `reservations` | `check_bookable_point()` | Ensures a new/moved `BOOKED` reservation targets an `OPERATIONAL` point; acquires `FOR SHARE` row lock on `charging_points`. |
| `session_parent_lock` | `BEFORE INSERT OR UPDATE OR DELETE` | `charging_sessions` | `lock_session_reservation()` | Locks parent reservation row(s) `FOR UPDATE` (ordered by `reservation_id` on update) to serialize concurrent changes. |
| `reservation_session_consistency` | `AFTER INSERT OR UPDATE OR DELETE` (`DEFERRABLE INITIALLY DEFERRED`) | `reservations` | `check_session_consistency()` | At commit, verifies `COMPLETED` reservations have a session within `[slot_start, slot_start + 1 hour]` and non-completed reservations have no session. |
| `session_reservation_consistency` | `AFTER INSERT OR UPDATE OR DELETE` (`DEFERRABLE INITIALLY DEFERRED`) | `charging_sessions` | `check_session_consistency()` | Companion deferred trigger ensuring session changes leave the parent reservation consistent at commit. |

---

## Analytics Views

Defined in `sql/05_analytics_views.sql`:

### `v_reservation_details`
Joins `reservations` with `ev_users`, `charging_points`, `stations`, and `LEFT JOIN charging_sessions`.
- **Columns:** `reservation_id`, `user_id`, `full_name`, `station_id`, `station_name`, `locality`, `point_id`, `connector_type`, `slot_start`, `status`, `session_id`, `start_time`, `end_time`, `energy_kwh`.

### `v_station_daily_energy`
Aggregates completed reservations per station and calendar date from `v_reservation_details` (`WHERE status = 'COMPLETED'`).
- **Columns:** `station_id`, `station_name`, `locality`, `usage_date`, `session_count`, `total_kwh`.

---

## Existing Analytics Queries (`sql/06_analytics_queries.sql`)

| ID | Description |
|---|---|
| `Q01` | Station capacity and operational points |
| `Q02` | Reservation status counts per user |
| `Q03` | Energy delivered by each station (including zero-session stations) |
| `Q04` | Daily completed energy |
| `Q05` | Top three users by delivered energy |
| `Q06` | Stations above mean station energy (including zero-energy stations) |
| `Q07` | Users with at least two reservations and their cancellation rate |
| `Q08` | Booked slots in the sample demonstration window (`2026-12-23` to `2026-12-25`) |
| `Q09` | Completed slot utilisation over five days (`2026-12-15` to `2026-12-20`), assuming 24-hour availability |
| `Q10` | Sessions above average energy |
| `Q11` | Daily reservation status trend |
| `Q12` | Highest-energy station each day, retaining ties (`DENSE_RANK()`) |

---

## Approved Sample Dataset (`sql/02_sample_data.sql`)

Expected row counts after loading the sample data once on a fresh database:
- `ev_users`: **8**
- `stations`: **6** (Whitefield, Electronic City, Indiranagar, Jayanagar, Hebbal, Marathahalli)
- `charging_points`: **12** (11 `OPERATIONAL`, 1 `OUT_OF_SERVICE` — point 12 at Marathahalli)
- `reservations`: **20** (**5** `BOOKED`, **3** `CANCELLED`, **12** `COMPLETED`)
- `charging_sessions`: **12** (one per completed reservation, `+5 min` to `+50 min` within the reserved hour, energy `3 + (reservation_id % 6) * 0.5` kWh)
