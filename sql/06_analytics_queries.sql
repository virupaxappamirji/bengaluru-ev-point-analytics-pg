\set ON_ERROR_STOP on
-- Run after 05_analytics_views.sql.
-- Q01 Station capacity and operational points
SELECT s.station_id, s.name, COUNT(p.point_id) AS total_points,
       SUM(CASE WHEN p.operational_status = 'OPERATIONAL' THEN 1 ELSE 0 END) AS operational_points
FROM stations s LEFT JOIN charging_points p ON p.station_id = s.station_id
GROUP BY s.station_id, s.name ORDER BY s.station_id;

-- Q02 Reservation status counts per user
SELECT u.user_id, u.full_name, COUNT(r.reservation_id) AS total,
       SUM(CASE WHEN r.status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed,
       SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
       SUM(CASE WHEN r.status = 'BOOKED' THEN 1 ELSE 0 END) AS booked
FROM ev_users u LEFT JOIN reservations r ON r.user_id = u.user_id
GROUP BY u.user_id, u.full_name ORDER BY u.user_id;

-- Q03 Energy delivered by each station, including stations with no sessions
SELECT s.station_id, s.name, COUNT(v.session_id) AS sessions,
       COALESCE(SUM(v.energy_kwh), 0) AS total_kwh
FROM stations s LEFT JOIN v_reservation_details v
  ON v.station_id = s.station_id AND v.status = 'COMPLETED'
GROUP BY s.station_id, s.name ORDER BY s.station_id;

-- Q04 Daily completed energy
SELECT usage_date, SUM(session_count) AS sessions, SUM(total_kwh) AS total_kwh
FROM v_station_daily_energy GROUP BY usage_date ORDER BY usage_date;

-- Q05 Top three users by delivered energy
SELECT user_id, full_name, SUM(energy_kwh) AS total_kwh
FROM v_reservation_details WHERE status = 'COMPLETED'
GROUP BY user_id, full_name ORDER BY total_kwh DESC, user_id LIMIT 3;

-- Q06 Stations above the mean station energy, including zero-energy stations
WITH station_totals AS (
    SELECT s.station_id, s.name, COALESCE(SUM(v.energy_kwh), 0) AS total_kwh
    FROM stations s LEFT JOIN v_reservation_details v
      ON v.station_id = s.station_id AND v.status = 'COMPLETED'
    GROUP BY s.station_id, s.name
)
SELECT station_id, name, total_kwh FROM station_totals
WHERE total_kwh > (SELECT AVG(total_kwh) FROM station_totals)
ORDER BY total_kwh DESC, station_id;

-- Q07 Users with at least two reservations and their cancellation rate
SELECT u.user_id, u.full_name, COUNT(*) AS total,
       SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
       ROUND(100.0 * SUM(CASE WHEN r.status = 'CANCELLED' THEN 1 ELSE 0 END) / COUNT(*), 2) AS cancel_pct
FROM ev_users u JOIN reservations r ON r.user_id = u.user_id
GROUP BY u.user_id, u.full_name HAVING COUNT(*) >= 2 ORDER BY u.user_id;

-- Q08 Booked slots in the sample demonstration window
SELECT reservation_id, full_name, station_name, point_id, slot_start
FROM v_reservation_details
WHERE status = 'BOOKED' AND slot_start >= '2026-12-23' AND slot_start < '2026-12-25'
ORDER BY slot_start, point_id;

-- Q09 Completed slot utilisation over five days, assuming 24-hour availability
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

-- Q10 Sessions above average energy
SELECT reservation_id, full_name, energy_kwh FROM v_reservation_details
WHERE energy_kwh > (SELECT AVG(energy_kwh) FROM charging_sessions)
ORDER BY energy_kwh DESC, reservation_id;

-- Q11 Daily reservation status trend
SELECT CAST(slot_start AS DATE) AS slot_date, COUNT(*) AS total,
       SUM(CASE WHEN status = 'BOOKED' THEN 1 ELSE 0 END) AS booked,
       SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed,
       SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled
FROM reservations GROUP BY CAST(slot_start AS DATE) ORDER BY slot_date;

-- Q12 Highest-energy station each day, retaining ties
WITH ranked AS (
    SELECT usage_date, station_id, station_name, total_kwh,
           DENSE_RANK() OVER (PARTITION BY usage_date ORDER BY total_kwh DESC) AS energy_rank
    FROM v_station_daily_energy
)
SELECT usage_date, station_name, total_kwh FROM ranked
WHERE energy_rank = 1 ORDER BY usage_date, station_id;
