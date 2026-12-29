\set ON_ERROR_STOP on
-- Counts expected immediately after loading the supplied sample data.
SELECT 'ev_users' AS table_name, count(*) AS rows FROM ev_users
UNION ALL SELECT 'stations', count(*) FROM stations
UNION ALL SELECT 'charging_points', count(*) FROM charging_points
UNION ALL SELECT 'reservations', count(*) FROM reservations
UNION ALL SELECT 'charging_sessions', count(*) FROM charging_sessions;

SELECT status, count(*) AS reservations FROM reservations GROUP BY status ORDER BY status;

-- Each violation query should return zero rows.
SELECT point_id, slot_start, count(*) FROM reservations
WHERE status <> 'CANCELLED'
GROUP BY point_id, slot_start HAVING count(*) > 1;

SELECT r.reservation_id, r.status, s.session_id
FROM reservations r LEFT JOIN charging_sessions s USING (reservation_id)
WHERE (r.status = 'COMPLETED' AND s.session_id IS NULL)
   OR (r.status <> 'COMPLETED' AND s.session_id IS NOT NULL)
   OR s.start_time < r.slot_start
   OR s.end_time > r.slot_start + INTERVAL '1 hour';

SELECT s.session_id FROM charging_sessions s
WHERE s.energy_kwh <= 0 OR s.end_time <= s.start_time;
