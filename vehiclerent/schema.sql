-- VehicleRent tables. Money is stored in whole rupees.
-- Dates are stored as text: YYYY-MM-DD, or YYYY-MM-DD HH:MM with a time.

CREATE TABLE IF NOT EXISTS customers (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL UNIQUE,
    email      TEXT,
    cnic       TEXT NOT NULL UNIQUE,
    licence_no TEXT NOT NULL,
    address    TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('owner', 'staff', 'customer')),
    customer_id   INTEGER UNIQUE REFERENCES customers (id),
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicles (
    id             INTEGER PRIMARY KEY,
    reg_no         TEXT NOT NULL UNIQUE,
    make           TEXT NOT NULL,
    model          TEXT NOT NULL,
    year           INTEGER NOT NULL,
    type           TEXT NOT NULL CHECK (type IN ('Hatchback', 'Sedan', 'SUV', 'Van', 'Pickup')),
    seats          INTEGER NOT NULL CHECK (seats BETWEEN 1 AND 60),
    gearbox        TEXT NOT NULL CHECK (gearbox IN ('Manual', 'Automatic')),
    colour         TEXT NOT NULL,
    daily_rate     INTEGER NOT NULL CHECK (daily_rate >= 0),
    deposit        INTEGER NOT NULL CHECK (deposit >= 0),
    odometer       INTEGER NOT NULL CHECK (odometer >= 0),
    out_of_service INTEGER NOT NULL DEFAULT 0 CHECK (out_of_service IN (0, 1)),
    status         TEXT NOT NULL DEFAULT 'Available'
                   CHECK (status IN ('Available', 'Reserved', 'Rented', 'Under Maintenance', 'Unavailable')),
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id            INTEGER PRIMARY KEY,
    ref           TEXT UNIQUE,
    customer_id   INTEGER NOT NULL REFERENCES customers (id),
    vehicle_id    INTEGER NOT NULL REFERENCES vehicles (id),
    pickup_at     TEXT NOT NULL,
    return_at     TEXT NOT NULL,
    days          INTEGER NOT NULL CHECK (days > 0),
    daily_rate    INTEGER NOT NULL CHECK (daily_rate >= 0),
    rental_fee    INTEGER NOT NULL CHECK (rental_fee >= 0),
    deposit       INTEGER NOT NULL CHECK (deposit >= 0),
    status        TEXT NOT NULL
                  CHECK (status IN ('Requested', 'Confirmed', 'Active', 'Completed', 'Cancelled')),
    note          TEXT,
    cancel_reason TEXT,
    created_at    TEXT NOT NULL,
    CHECK (return_at > pickup_at)
);
CREATE INDEX IF NOT EXISTS bookings_by_vehicle ON bookings (vehicle_id, status, pickup_at);

-- One agreement for each booking. Handover and return are filled in later.
CREATE TABLE IF NOT EXISTS agreements (
    id           INTEGER PRIMARY KEY,
    ref          TEXT UNIQUE,
    booking_id   INTEGER NOT NULL UNIQUE REFERENCES bookings (id),
    terms        TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    out_at       TEXT,
    out_odometer INTEGER,
    out_fuel     TEXT,
    out_notes    TEXT,
    in_at        TEXT,
    in_odometer  INTEGER,
    in_fuel      TEXT,
    in_notes     TEXT,
    CHECK (in_odometer IS NULL OR in_odometer >= out_odometer)
);

CREATE TABLE IF NOT EXISTS charges (
    id         INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES bookings (id),
    kind       TEXT NOT NULL CHECK (kind IN ('Late return', 'Damage', 'Other')),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    reason     TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    id         INTEGER PRIMARY KEY,
    receipt_no TEXT UNIQUE,
    booking_id INTEGER NOT NULL REFERENCES bookings (id),
    kind       TEXT NOT NULL CHECK (kind IN ('Rental', 'Deposit', 'Rental refund', 'Deposit refund')),
    amount     INTEGER NOT NULL CHECK (amount > 0),
    method     TEXT NOT NULL CHECK (method IN ('Cash', 'Bank transfer', 'Card', 'Online')),
    reference  TEXT,
    status     TEXT NOT NULL CHECK (status IN ('Waiting', 'Successful', 'Failed')),
    token      TEXT UNIQUE,
    paid_at    TEXT NOT NULL,
    taken_by   INTEGER REFERENCES users (id)
);

CREATE TABLE IF NOT EXISTS maintenance (
    id           INTEGER PRIMARY KEY,
    vehicle_id   INTEGER NOT NULL REFERENCES vehicles (id),
    type         TEXT NOT NULL CHECK (type IN ('Service', 'Repair', 'Inspection')),
    description  TEXT NOT NULL,
    provider     TEXT NOT NULL,
    starts_on    TEXT NOT NULL,
    expected_end TEXT NOT NULL,
    cost         INTEGER CHECK (cost >= 0),
    status       TEXT NOT NULL CHECK (status IN ('Scheduled', 'In progress', 'Completed')),
    completed_on TEXT,
    work_done    TEXT,
    created_at   TEXT NOT NULL,
    CHECK (expected_end >= starts_on)
);

CREATE TABLE IF NOT EXISTS expenses (
    id             INTEGER PRIMARY KEY,
    spent_on       TEXT NOT NULL,
    category       TEXT NOT NULL,
    description    TEXT NOT NULL,
    amount         INTEGER NOT NULL CHECK (amount > 0),
    vehicle_id     INTEGER REFERENCES vehicles (id),
    maintenance_id INTEGER UNIQUE REFERENCES maintenance (id),
    created_at     TEXT NOT NULL
);

-- What happened to a vehicle or booking, when, and who did it.
CREATE TABLE IF NOT EXISTS history (
    id        INTEGER PRIMARY KEY,
    subject   TEXT NOT NULL CHECK (subject IN ('vehicle', 'booking')),
    record_id INTEGER NOT NULL,
    happened  TEXT NOT NULL,
    at        TEXT NOT NULL,
    user_id   INTEGER REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS history_by_record ON history (subject, record_id);
