-- Run in ev_charging on a fresh database.
\set ON_ERROR_STOP on
BEGIN;

CREATE TABLE ev_users (
    user_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL CHECK (btrim(full_name) <> ''),
    email VARCHAR(254) NOT NULL UNIQUE
        CHECK (email = lower(btrim(email)) AND email <> '')
);

CREATE TABLE stations (
    station_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(100) NOT NULL CHECK (btrim(name) <> ''),
    locality VARCHAR(80) NOT NULL CHECK (btrim(locality) <> ''),
    address TEXT NOT NULL CHECK (btrim(address) <> '')
);

CREATE TABLE charging_points (
    point_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id INTEGER NOT NULL REFERENCES stations(station_id) ON DELETE RESTRICT,
    connector_type VARCHAR(20) NOT NULL
        CHECK (connector_type IN ('CCS2', 'TYPE2', 'CHADEMO')),
    power_kw NUMERIC(6,2) NOT NULL CHECK (power_kw > 0),
    operational_status VARCHAR(20) NOT NULL DEFAULT 'OPERATIONAL'
        CHECK (operational_status IN ('OPERATIONAL', 'OUT_OF_SERVICE'))
);

CREATE TABLE reservations (
    reservation_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES ev_users(user_id) ON DELETE RESTRICT,
    point_id INTEGER NOT NULL REFERENCES charging_points(point_id) ON DELETE RESTRICT,
    slot_start TIMESTAMP NOT NULL CHECK (slot_start = date_trunc('hour', slot_start)),
    status VARCHAR(12) NOT NULL DEFAULT 'BOOKED'
        CHECK (status IN ('BOOKED', 'COMPLETED', 'CANCELLED'))
);

-- Completed reservations retain the slot; cancelled reservations release it.
CREATE UNIQUE INDEX uq_reservation_slot
    ON reservations (point_id, slot_start) WHERE status <> 'CANCELLED';

CREATE TABLE charging_sessions (
    session_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id INTEGER NOT NULL UNIQUE
        REFERENCES reservations(reservation_id) ON DELETE RESTRICT,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL CHECK (end_time > start_time),
    energy_kwh NUMERIC(8,2) NOT NULL CHECK (energy_kwh > 0)
);

-- Check availability when a booking is created or moved to a new slot.
-- Lock the point while checking so its status cannot change during booking.
CREATE FUNCTION check_bookable_point() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE point_status TEXT;
BEGIN
    IF NEW.status = 'BOOKED' THEN
        IF TG_OP = 'UPDATE' THEN
            IF OLD.status = 'BOOKED' AND OLD.point_id = NEW.point_id
               AND OLD.slot_start = NEW.slot_start THEN
                RETURN NEW;
            END IF;
        END IF;
        SELECT operational_status INTO point_status
        FROM charging_points WHERE point_id = NEW.point_id FOR SHARE;
        IF point_status IS DISTINCT FROM 'OPERATIONAL' THEN
            RAISE EXCEPTION 'Charging point % is unavailable', NEW.point_id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER booking_point_check
    BEFORE INSERT OR UPDATE ON reservations
    FOR EACH ROW EXECUTE FUNCTION check_bookable_point();

-- Serialize session changes with changes to their parent reservations.
CREATE FUNCTION lock_session_reservation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        PERFORM 1 FROM reservations WHERE reservation_id = NEW.reservation_id FOR UPDATE;
        RETURN NEW;
    ELSIF TG_OP = 'DELETE' THEN
        PERFORM 1 FROM reservations WHERE reservation_id = OLD.reservation_id FOR UPDATE;
        RETURN OLD;
    ELSE
        PERFORM 1 FROM reservations
        WHERE reservation_id IN (OLD.reservation_id, NEW.reservation_id)
        ORDER BY reservation_id FOR UPDATE;
        RETURN NEW;
    END IF;
END;
$$;
CREATE TRIGGER session_parent_lock
    BEFORE INSERT OR UPDATE OR DELETE ON charging_sessions
    FOR EACH ROW EXECUTE FUNCTION lock_session_reservation();

-- At commit, a completed reservation must have a session within its slot.
-- Other statuses must have no session. Both rows can be changed in one transaction.
CREATE FUNCTION check_session_consistency() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    ids INTEGER[];
    rid INTEGER;
    r_status TEXT;
    r_slot TIMESTAMP;
    s_start TIMESTAMP;
    s_end TIMESTAMP;
BEGIN
    IF TG_OP = 'INSERT' THEN
        ids := ARRAY[NEW.reservation_id];
    ELSIF TG_OP = 'DELETE' THEN
        ids := ARRAY[OLD.reservation_id];
    ELSE
        ids := ARRAY[OLD.reservation_id, NEW.reservation_id];
    END IF;
    FOREACH rid IN ARRAY ids LOOP
        SELECT status, slot_start INTO r_status, r_slot
        FROM reservations WHERE reservation_id = rid;
        IF NOT FOUND THEN CONTINUE; END IF;
        SELECT start_time, end_time INTO s_start, s_end
        FROM charging_sessions WHERE reservation_id = rid;
        IF r_status = 'COMPLETED' THEN
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Completed reservation % requires a session', rid;
            END IF;
            IF s_start < r_slot OR s_end > r_slot + INTERVAL '1 hour' THEN
                RAISE EXCEPTION 'Session for reservation % must fit its slot', rid;
            END IF;
        ELSIF FOUND THEN
            RAISE EXCEPTION 'Reservation % must be completed to have a session', rid;
        END IF;
    END LOOP;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER reservation_session_consistency
    AFTER INSERT OR UPDATE OR DELETE ON reservations
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_session_consistency();
CREATE CONSTRAINT TRIGGER session_reservation_consistency
    AFTER INSERT OR UPDATE OR DELETE ON charging_sessions
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_session_consistency();

COMMIT;
