\set ON_ERROR_STOP on
BEGIN;
CREATE INDEX idx_points_station ON charging_points(station_id);
CREATE INDEX idx_reservations_user_slot ON reservations(user_id, slot_start);
CREATE INDEX idx_reservations_slot ON reservations(slot_start);
-- The session reservation_id and active booking indexes already exist as unique indexes.
COMMIT;
