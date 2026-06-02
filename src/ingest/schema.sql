-- Normalized relational schema for the hotel bookings database.
-- 4 dimension tables + 1 fact table (bookings) + 1 transaction table (payments),
-- related by foreign keys. Built from the real hotel_bookings.csv; the payments
-- table is synthesized to reconcile with each booking's realised value.

PRAGMA foreign_keys = ON;

-- legacy objects from the flat-table version (drop the view before the table name)
DROP VIEW  IF EXISTS bookings;
DROP TABLE IF EXISTS raw_bookings;

DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS bookings;
DROP TABLE IF EXISTS hotels;
DROP TABLE IF EXISTS countries;
DROP TABLE IF EXISTS room_types;
DROP TABLE IF EXISTS market_segments;

-- ---- Dimensions ---------------------------------------------------------
CREATE TABLE hotels (
    hotel_id    INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,     -- 'City Hotel' | 'Resort Hotel'
    total_rooms INTEGER NOT NULL          -- inventory, used for RevPAR/occupancy
);

CREATE TABLE countries (
    country_code TEXT PRIMARY KEY,        -- ISO-3, e.g. 'PRT'; 'UNK' for unknown
    country_name TEXT NOT NULL,
    continent    TEXT
);

CREATE TABLE room_types (
    room_type_id INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,    -- 'A'..'L' (anonymised in source data)
    description  TEXT,                    -- synthetic label
    base_rate    REAL                     -- synthetic rack rate (reference only)
);

CREATE TABLE market_segments (
    segment_id INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE       -- 'Online TA','Direct','Corporate','Groups'...
);

-- ---- Fact table ---------------------------------------------------------
CREATE TABLE bookings (
    booking_id                  INTEGER PRIMARY KEY,
    hotel_id                    INTEGER NOT NULL REFERENCES hotels(hotel_id),
    country_code                TEXT    REFERENCES countries(country_code),
    segment_id                  INTEGER REFERENCES market_segments(segment_id),
    reserved_room_type_id       INTEGER REFERENCES room_types(room_type_id),
    assigned_room_type_id       INTEGER REFERENCES room_types(room_type_id),
    -- low-cardinality booking attributes kept on the fact row
    customer_type               TEXT,     -- 'Transient','Contract','Group','Transient-Party'
    distribution_channel        TEXT,     -- 'TA/TO','Direct','Corporate'...
    meal                        TEXT,     -- 'BB','HB','FB','SC','Undefined'
    deposit_type                TEXT,     -- 'No Deposit','Non Refund','Refundable'
    is_repeated_guest           INTEGER,
    -- dates
    arrival_date                TEXT,     -- ISO 'YYYY-MM-DD'
    arrival_date_year           INTEGER,
    arrival_date_month          TEXT,     -- full month name
    arrival_date_week_number    INTEGER,
    lead_time                   INTEGER,  -- days between booking and arrival
    -- stay + party
    stays_in_weekend_nights     INTEGER,
    stays_in_week_nights        INTEGER,
    adults                      INTEGER,
    children                    INTEGER,
    babies                      INTEGER,
    -- money + status
    adr                         REAL,     -- Average Daily Rate (actual rate paid)
    is_canceled                 INTEGER,  -- 1 = cancelled
    booking_changes             INTEGER,
    days_in_waiting_list        INTEGER,
    required_car_parking_spaces INTEGER,
    total_of_special_requests   INTEGER,
    reservation_status          TEXT,     -- 'Check-Out','Canceled','No-Show'
    reservation_status_date     TEXT
);

-- ---- Transactions -------------------------------------------------------
CREATE TABLE payments (
    payment_id   INTEGER PRIMARY KEY,
    booking_id   INTEGER NOT NULL REFERENCES bookings(booking_id),
    payment_type TEXT NOT NULL,           -- 'deposit' | 'balance' | 'prepaid'
    amount       REAL NOT NULL,           -- positive cash collected
    payment_date TEXT                     -- ISO 'YYYY-MM-DD'
);

-- ---- Indexes ------------------------------------------------------------
CREATE INDEX idx_bookings_hotel   ON bookings(hotel_id);
CREATE INDEX idx_bookings_segment ON bookings(segment_id);
CREATE INDEX idx_bookings_country ON bookings(country_code);
CREATE INDEX idx_bookings_arrival ON bookings(arrival_date);
CREATE INDEX idx_bookings_year    ON bookings(arrival_date_year);
CREATE INDEX idx_payments_booking ON payments(booking_id);
CREATE INDEX idx_payments_date    ON payments(payment_date);
