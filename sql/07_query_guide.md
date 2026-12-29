# Phase 5 — SQL query guide

Expected results use the Phase 4 sample data. Results were calculated with a local SQLite check of the equivalent queries. PostgreSQL execution is still required for confirmation.

## Q01 — How many charging points does each station have, and how many are operational?

```sql
SELECT s.station_id, s.name, COUNT(p.point_id) AS total_points,
       SUM(CASE WHEN p.operational_status = 'OPERATIONAL' THEN 1 ELSE 0 END) AS operational_points
FROM stations s LEFT JOIN charging_points p ON p.station_id = s.station_id
GROUP BY s.station_id, s.name ORDER BY s.station_id;
```

**Explanation**
A left join retains stations with no points. Conditional sums count operational points.

**Expected output**

| station_id | name | total_points | operational_points |
| --- | --- | --- | --- |
| 1 | Whitefield Charge Hub | 2 | 2 |
| 2 | Electronic City Charge Hub | 2 | 2 |
| 3 | Indiranagar Charge Hub | 2 | 2 |
| 4 | Jayanagar Charge Hub | 2 | 2 |
| 5 | Hebbal Charge Hub | 2 | 2 |
| 6 | Marathahalli Charge Hub | 2 | 1 |

## Q02 — How many bookings of each status does each user have?

```sql
SELECT u.user_id, u.full_name, COUNT(r.reservation_id) AS total,
       SUM(CASE WHEN r.status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed,
       SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
       SUM(CASE WHEN r.status = 'BOOKED' THEN 1 ELSE 0 END) AS booked
FROM ev_users u LEFT JOIN reservations r ON r.user_id = u.user_id
GROUP BY u.user_id, u.full_name ORDER BY u.user_id;
```

**Explanation**
Group reservations by user and count each status with conditional sums.

**Expected output**

| user_id | full_name | total | completed | cancelled | booked |
| --- | --- | --- | --- | --- | --- |
| 1 | Asha Rao | 4 | 3 | 0 | 1 |
| 2 | Rahul Shetty | 3 | 2 | 1 | 0 |
| 3 | Meera Nair | 3 | 2 | 1 | 0 |
| 4 | Arjun Kumar | 2 | 1 | 0 | 1 |
| 5 | Neha Bhat | 2 | 1 | 0 | 1 |
| 6 | Vikram Rao | 2 | 1 | 0 | 1 |
| 7 | Divya Jain | 2 | 1 | 0 | 1 |
| 8 | Kiran Gowda | 2 | 1 | 1 | 0 |

## Q03 — How much energy has each station delivered?

```sql
SELECT s.station_id, s.name, COUNT(v.session_id) AS sessions,
       COALESCE(SUM(v.energy_kwh), 0) AS total_kwh
FROM stations s LEFT JOIN v_reservation_details v
  ON v.station_id = s.station_id AND v.status = 'COMPLETED'
GROUP BY s.station_id, s.name ORDER BY s.station_id;
```

**Explanation**
Join the reservation view to stations and sum completed energy. Stations without sessions show zero.

**Expected output**

| station_id | name | sessions | total_kwh |
| --- | --- | --- | --- |
| 1 | Whitefield Charge Hub | 4 | 16.00 |
| 2 | Electronic City Charge Hub | 2 | 9.00 |
| 3 | Indiranagar Charge Hub | 2 | 10.00 |
| 4 | Jayanagar Charge Hub | 2 | 8.50 |
| 5 | Hebbal Charge Hub | 1 | 3.50 |
| 6 | Marathahalli Charge Hub | 1 | 4.00 |

## Q04 — How much energy was delivered each day?

```sql
SELECT usage_date, SUM(session_count) AS sessions, SUM(total_kwh) AS total_kwh
FROM v_station_daily_energy GROUP BY usage_date ORDER BY usage_date;
```

**Explanation**
Sum the daily view across stations. Dates follow the reserved slot date.

**Expected output**

| usage_date | sessions | total_kwh |
| --- | --- | --- |
| 2026-12-15 | 3 | 12.00 |
| 2026-12-16 | 3 | 13.50 |
| 2026-12-17 | 2 | 7.50 |
| 2026-12-18 | 3 | 15.00 |
| 2026-12-19 | 1 | 3.00 |

## Q05 — Which three users consumed the most charging energy?

```sql
SELECT user_id, full_name, SUM(energy_kwh) AS total_kwh
FROM v_reservation_details WHERE status = 'COMPLETED'
GROUP BY user_id, full_name ORDER BY total_kwh DESC, user_id LIMIT 3;
```

**Explanation**
Sum completed energy by user and sort descending. User ID breaks ties.

**Expected output**

| user_id | full_name | total_kwh |
| --- | --- | --- |
| 1 | Asha Rao | 12.00 |
| 3 | Meera Nair | 9.00 |
| 2 | Rahul Shetty | 7.50 |

## Q06 — Which stations exceed the average station energy?

```sql
WITH station_totals AS (
    SELECT s.station_id, s.name, COALESCE(SUM(v.energy_kwh), 0) AS total_kwh
    FROM stations s LEFT JOIN v_reservation_details v
      ON v.station_id = s.station_id AND v.status = 'COMPLETED'
    GROUP BY s.station_id, s.name
)
SELECT station_id, name, total_kwh FROM station_totals
WHERE total_kwh > (SELECT AVG(total_kwh) FROM station_totals)
ORDER BY total_kwh DESC, station_id;
```

**Explanation**
The CTE calculates station totals, including zero totals. A subquery calculates their mean.

**Expected output**

| station_id | name | total_kwh |
| --- | --- | --- |
| 1 | Whitefield Charge Hub | 16.00 |
| 3 | Indiranagar Charge Hub | 10.00 |
| 2 | Electronic City Charge Hub | 9.00 |

## Q07 — What is the cancellation rate for users with at least two reservations?

```sql
SELECT u.user_id, u.full_name, COUNT(*) AS total,
       SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
       ROUND(100.0 * SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) / COUNT(*), 2) AS cancel_pct
FROM ev_users u JOIN reservations r ON r.user_id = u.user_id
GROUP BY u.user_id, u.full_name HAVING COUNT(*) >= 2 ORDER BY u.user_id;
```

**Explanation**
HAVING filters user groups. The percentage is cancelled reservations divided by all reservations.

**Expected output**

| user_id | full_name | total | cancelled | cancel_pct |
| --- | --- | --- | --- | --- |
| 1 | Asha Rao | 4 | 0 | 0.00 |
| 2 | Rahul Shetty | 3 | 1 | 33.33 |
| 3 | Meera Nair | 3 | 1 | 33.33 |
| 4 | Arjun Kumar | 2 | 0 | 0.00 |
| 5 | Neha Bhat | 2 | 0 | 0.00 |
| 6 | Vikram Rao | 2 | 0 | 0.00 |
| 7 | Divya Jain | 2 | 0 | 0.00 |
| 8 | Kiran Gowda | 2 | 1 | 50.00 |

## Q08 — Which bookings fall in the demonstration window?

```sql
SELECT reservation_id, full_name, station_name, point_id, slot_start
FROM v_reservation_details
WHERE status = 'BOOKED' AND slot_start >= '2026-12-23' AND slot_start < '2026-12-25'
ORDER BY slot_start, point_id;
```

**Explanation**
Filter booked reservations by a half-open date range, then show user and station details.

**Expected output**

| reservation_id | full_name | station_name | point_id | slot_start |
| --- | --- | --- | --- | --- |
| 13 | Arjun Kumar | Whitefield Charge Hub | 1 | 2026-12-23 09:00 |
| 14 | Neha Bhat | Electronic City Charge Hub | 4 | 2026-12-23 10:00 |
| 15 | Vikram Rao | Indiranagar Charge Hub | 5 | 2026-12-23 11:00 |
| 16 | Divya Jain | Hebbal Charge Hub | 10 | 2026-12-24 14:00 |
| 17 | Asha Rao | Marathahalli Charge Hub | 11 | 2026-12-24 15:00 |

## Q09 — What percentage of installed hourly slots was completed at each station?

```sql
WITH point_counts AS (
    SELECT station_id, COUNT(*) AS points FROM charging_points GROUP BY station_id
), completed AS (
    SELECT station_id, COUNT(*) AS slots FROM v_reservation_details
    WHERE status = 'COMPLETED' AND slot_start >= '2026-12-15' AND slot_start < '2026-12-20'
    GROUP BY station_id
)
SELECT s.station_id, s.name, COALESCE(c.slots, 0) AS completed_slots,
       ROUND(100.0 * COALESCE(c.slots, 0) / (p.points * 5 * 24), 2) AS utilisation_pct
FROM stations s JOIN point_counts p ON p.station_id = s.station_id
LEFT JOIN completed c ON c.station_id = s.station_id ORDER BY s.station_id;
```

**Explanation**
Divide completed slots by installed points × 5 days × 24 hours. This is a slot-based proxy assuming 24-hour availability, including out-of-service points. Stations without installed points are omitted.

**Expected output**

| station_id | name | completed_slots | utilisation_pct |
| --- | --- | --- | --- |
| 1 | Whitefield Charge Hub | 4 | 1.67 |
| 2 | Electronic City Charge Hub | 2 | 0.83 |
| 3 | Indiranagar Charge Hub | 2 | 0.83 |
| 4 | Jayanagar Charge Hub | 2 | 0.83 |
| 5 | Hebbal Charge Hub | 1 | 0.42 |
| 6 | Marathahalli Charge Hub | 1 | 0.42 |

## Q10 — Which sessions delivered more energy than the overall average?

```sql
SELECT reservation_id, full_name, energy_kwh FROM v_reservation_details
WHERE energy_kwh > (SELECT AVG(energy_kwh) FROM charging_sessions)
ORDER BY energy_kwh DESC, reservation_id;
```

**Explanation**
A scalar subquery calculates the average session energy for comparison.

**Expected output**

| reservation_id | full_name | energy_kwh |
| --- | --- | --- |
| 5 | Neha Bhat | 5.50 |
| 11 | Asha Rao | 5.50 |
| 4 | Arjun Kumar | 5.00 |
| 10 | Divya Jain | 5.00 |
| 3 | Meera Nair | 4.50 |
| 9 | Meera Nair | 4.50 |

## Q11 — How do reservation statuses vary by date?

```sql
SELECT CAST(slot_start AS DATE) AS slot_date, COUNT(*) AS total,
       SUM(CASE WHEN status = 'BOOKED' THEN 1 ELSE 0 END) AS booked,
       SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed,
       SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled
FROM reservations GROUP BY CAST(slot_start AS DATE) ORDER BY slot_date;
```

**Explanation**
Group by the slot date and count each status.

**Expected output**

| slot_date | total | booked | completed | cancelled |
| --- | --- | --- | --- | --- |
| 2026-12-15 | 3 | 0 | 3 | 0 |
| 2026-12-16 | 3 | 0 | 3 | 0 |
| 2026-12-17 | 2 | 0 | 2 | 0 |
| 2026-12-18 | 3 | 0 | 3 | 0 |
| 2026-12-19 | 1 | 0 | 1 | 0 |
| 2026-12-23 | 4 | 3 | 0 | 1 |
| 2026-12-24 | 3 | 2 | 0 | 1 |
| 2026-12-25 | 1 | 0 | 0 | 1 |

## Q12 — Which station delivered the most energy on each day?

```sql
WITH ranked AS (
    SELECT usage_date, station_id, station_name, total_kwh,
           DENSE_RANK() OVER (PARTITION BY usage_date ORDER BY total_kwh DESC) AS energy_rank
    FROM v_station_daily_energy
)
SELECT usage_date, station_name, total_kwh FROM ranked
WHERE energy_rank = 1 ORDER BY usage_date, station_id;
```

**Explanation**
DENSE_RANK ranks stations within each day and retains ties.

**Expected output**

| usage_date | station_name | total_kwh |
| --- | --- | --- |
| 2026-12-15 | Whitefield Charge Hub | 7.50 |
| 2026-12-16 | Jayanagar Charge Hub | 5.50 |
| 2026-12-17 | Marathahalli Charge Hub | 4.00 |
| 2026-12-18 | Whitefield Charge Hub | 5.50 |
| 2026-12-19 | Jayanagar Charge Hub | 3.00 |
