SET search_path TO dardoc_ops;

CREATE TABLE IF NOT EXISTS services (
    service_id     UUID         PRIMARY KEY DEFAULT uuid_generate_v4(),
    service_name   VARCHAR(100) NOT NULL UNIQUE,
    category       VARCHAR(50)  NOT NULL,
    duration_hours SMALLINT     NOT NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pricing (
    pricing_id  UUID          PRIMARY KEY DEFAULT uuid_generate_v4(),
    service_id  UUID          NOT NULL REFERENCES services(service_id),
    tier        VARCHAR(20)   NOT NULL CHECK (tier IN ('standard','premium','express')),
    price_aed   NUMERIC(10,2) NOT NULL,
    valid_from  DATE          NOT NULL,
    valid_to    DATE,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    UNIQUE (service_id, tier)
);

CREATE TABLE IF NOT EXISTS nurses (
    nurse_id       UUID         PRIMARY KEY DEFAULT uuid_generate_v4(),
    full_name      VARCHAR(150) NOT NULL,
    nationality    VARCHAR(50)  NOT NULL,
    emirate        VARCHAR(50)  NOT NULL,
    district       VARCHAR(100) NOT NULL,
    specialization VARCHAR(50)  NOT NULL,
    years_exp      SMALLINT     NOT NULL,
    status         VARCHAR(20)  NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active','inactive','on_leave')),
    joined_date    DATE         NOT NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id  UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    full_name    VARCHAR(150) NOT NULL,
    nationality  VARCHAR(50)  NOT NULL,
    emirate      VARCHAR(50)  NOT NULL,
    district     VARCHAR(100) NOT NULL,
    age_group    VARCHAR(20)  NOT NULL,
    gender       CHAR(1)      NOT NULL CHECK (gender IN ('M','F')),
    signup_date  DATE         NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id          UUID          PRIMARY KEY DEFAULT uuid_generate_v4(),
    customer_id         UUID          NOT NULL REFERENCES customers(customer_id),
    nurse_id            UUID          REFERENCES nurses(nurse_id),
    service_id          UUID          NOT NULL REFERENCES services(service_id),
    pricing_id          UUID          NOT NULL REFERENCES pricing(pricing_id),
    booking_date        DATE          NOT NULL,
    scheduled_start     TIMESTAMPTZ   NOT NULL,
    scheduled_end       TIMESTAMPTZ   NOT NULL,
    actual_start        TIMESTAMPTZ,
    actual_end          TIMESTAMPTZ,
    status              VARCHAR(20)   NOT NULL
                        CHECK (status IN ('completed','cancelled','no_show','confirmed','pending')),
    cancellation_reason VARCHAR(200),
    emirate             VARCHAR(50)   NOT NULL,
    district            VARCHAR(100)  NOT NULL,
    total_amount_aed    NUMERIC(10,2) NOT NULL,
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_bookings_date     ON bookings(booking_date);
CREATE INDEX IF NOT EXISTS idx_bookings_customer ON bookings(customer_id);
CREATE INDEX IF NOT EXISTS idx_bookings_nurse    ON bookings(nurse_id);
CREATE INDEX IF NOT EXISTS idx_bookings_status   ON bookings(status);
CREATE INDEX IF NOT EXISTS idx_bookings_emirate  ON bookings(emirate);
CREATE INDEX IF NOT EXISTS idx_bookings_service  ON bookings(service_id);

-- Phase 1 tables: services, pricing, nurses, customers, bookings
