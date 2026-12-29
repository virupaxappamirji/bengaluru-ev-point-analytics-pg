\set ON_ERROR_STOP on
BEGIN;
CREATE OR REPLACE VIEW v_reservation_details AS
SELECT r.reservation_id, u.user_id, u.full_name, s.station_id,
       s.name AS station_name, s.locality, p.point_id, p.connector_type,
       r.slot_start, r.status, cs.session_id, cs.start_time, cs.end_time, cs.energy_kwh
FROM reservations r
JOIN ev_users u ON u.user_id = r.user_id
JOIN charging_points p ON p.point_id = r.point_id
JOIN stations s ON s.station_id = p.station_id
LEFT JOIN charging_sessions cs ON cs.reservation_id = r.reservation_id;

CREATE OR REPLACE VIEW v_station_daily_energy AS
SELECT station_id, station_name, locality, CAST(slot_start AS DATE) AS usage_date,
       COUNT(*) AS session_count, SUM(energy_kwh) AS total_kwh
FROM v_reservation_details
WHERE status = 'COMPLETED'
GROUP BY station_id, station_name, locality, CAST(slot_start AS DATE);
COMMIT;
