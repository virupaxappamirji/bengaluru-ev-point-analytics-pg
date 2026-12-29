-- Simulated Bengaluru data. Run once on the empty schema.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO ev_users (full_name, email) VALUES
('Asha Rao', 'asha@example.com'),
('Rahul Shetty', 'rahul@example.com'),
('Meera Nair', 'meera@example.com'),
('Arjun Kumar', 'arjun@example.com'),
('Neha Bhat', 'neha@example.com'),
('Vikram Rao', 'vikram@example.com'),
('Divya Jain', 'divya@example.com'),
('Kiran Gowda', 'kiran@example.com');

INSERT INTO stations (name, locality, address) VALUES
('Whitefield Charge Hub', 'Whitefield', 'ITPL Main Road, Whitefield, Bengaluru'),
('Electronic City Charge Hub', 'Electronic City', 'Phase 1 Main Road, Electronic City, Bengaluru'),
('Indiranagar Charge Hub', 'Indiranagar', '100 Feet Road, Indiranagar, Bengaluru'),
('Jayanagar Charge Hub', 'Jayanagar', '4th Block, Jayanagar, Bengaluru'),
('Hebbal Charge Hub', 'Hebbal', 'Hebbal Main Road, Bengaluru'),
('Marathahalli Charge Hub', 'Marathahalli', 'Outer Ring Road, Marathahalli, Bengaluru');

INSERT INTO charging_points (station_id, connector_type, power_kw, operational_status) VALUES
(1, 'CCS2', 60, 'OPERATIONAL'), (1, 'TYPE2', 22, 'OPERATIONAL'),
(2, 'CCS2', 50, 'OPERATIONAL'), (2, 'TYPE2', 7.4, 'OPERATIONAL'),
(3, 'CCS2', 60, 'OPERATIONAL'), (3, 'TYPE2', 22, 'OPERATIONAL'),
(4, 'TYPE2', 7.4, 'OPERATIONAL'), (4, 'CCS2', 50, 'OPERATIONAL'),
(5, 'CCS2', 60, 'OPERATIONAL'), (5, 'TYPE2', 22, 'OPERATIONAL'),
(6, 'CCS2', 50, 'OPERATIONAL'), (6, 'TYPE2', 7.4, 'OUT_OF_SERVICE');

INSERT INTO reservations (user_id, point_id, slot_start, status) VALUES
(1, 1, '2026-12-15 09:00', 'COMPLETED'),
(2, 2, '2026-12-15 10:00', 'COMPLETED'),
(3, 3, '2026-12-15 11:00', 'COMPLETED'),
(4, 5, '2026-12-16 09:00', 'COMPLETED'),
(5, 7, '2026-12-16 10:00', 'COMPLETED'),
(1, 1, '2026-12-16 11:00', 'COMPLETED'),
(2, 9, '2026-12-17 14:00', 'COMPLETED'),
(6, 11, '2026-12-17 15:00', 'COMPLETED'),
(3, 3, '2026-12-18 09:00', 'COMPLETED'),
(7, 6, '2026-12-18 10:00', 'COMPLETED'),
(1, 1, '2026-12-18 11:00', 'COMPLETED'),
(8, 8, '2026-12-19 12:00', 'COMPLETED'),
(4, 1, '2026-12-23 09:00', 'BOOKED'),
(5, 4, '2026-12-23 10:00', 'BOOKED'),
(6, 5, '2026-12-23 11:00', 'BOOKED'),
(7, 10, '2026-12-24 14:00', 'BOOKED'),
(1, 11, '2026-12-24 15:00', 'BOOKED'),
(2, 1, '2026-12-23 09:00', 'CANCELLED'),
(3, 7, '2026-12-24 12:00', 'CANCELLED'),
(8, 3, '2026-12-25 16:00', 'CANCELLED');

-- One session per completed reservation, within its one-hour slot.
INSERT INTO charging_sessions (reservation_id, start_time, end_time, energy_kwh)
SELECT reservation_id, slot_start + INTERVAL '5 minutes',
       slot_start + INTERVAL '50 minutes', 3 + (reservation_id % 6) * 0.5
FROM reservations WHERE status = 'COMPLETED';
COMMIT;
