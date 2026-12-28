CREATE TABLE IF NOT EXISTS customers (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    address TEXT NOT NULL,
    dnd BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS technicians (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(id),
    visit_date DATE NOT NULL,
    slot TEXT NOT NULL CHECK (slot IN ('10-12', '12-14', '14-16', '16-18')),
    appliance TEXT NOT NULL,
    problem TEXT,
    landmark TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'confirmed', 'cancelled', 'reschedule', 'human', 'dnd')
    )
);

CREATE INDEX IF NOT EXISTS idx_visits_date_status ON visits (visit_date, status);

CREATE TABLE IF NOT EXISTS waiting_list (
    id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(id),
    visit_date DATE NOT NULL,
    preferred_slot TEXT NOT NULL CHECK (preferred_slot IN ('10-12', '12-14', '14-16', '16-18')),
    appliance TEXT NOT NULL,
    position INT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'scheduled', 'unplaced'))
);

CREATE TABLE IF NOT EXISTS call_responses (
    id SERIAL PRIMARY KEY,
    visit_id INT NOT NULL REFERENCES visits(id),
    attempt INT NOT NULL DEFAULT 1,
    key_pressed TEXT,
    outcome TEXT NOT NULL CHECK (
        outcome IN ('confirmed', 'cancelled', 'reschedule', 'invalid_key', 'no_answer', 'human', 'dnd')
    ),
    raw_reply TEXT,
    language TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_call_responses_visit ON call_responses (visit_id);

CREATE TABLE IF NOT EXISTS schedule (
    id SERIAL PRIMARY KEY,
    visit_id INT NOT NULL UNIQUE REFERENCES visits(id),
    technician_id INT NOT NULL REFERENCES technicians(id),
    visit_date DATE NOT NULL,
    slot TEXT NOT NULL CHECK (slot IN ('10-12', '12-14', '14-16', '16-18')),
    reason TEXT NOT NULL,
    -- Prevents two visits from ever taking the same technician slot.
    UNIQUE (technician_id, visit_date, slot)
);
