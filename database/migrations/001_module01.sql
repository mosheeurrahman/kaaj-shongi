
-- =====================================================
-- KAAJSHONGI
-- MODULE 1: INITIAL DATABASE SCHEMA
-- PostgreSQL | Neon | Raw SQL
-- =====================================================

BEGIN;

-- =====================================================
-- 1. CUSTOMERS
-- =====================================================

CREATE TABLE customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    phone_no VARCHAR(25),
    address TEXT
);

-- Email must be unique within customers, ignoring case.
CREATE UNIQUE INDEX uq_customers_email
ON customers (LOWER(email));


-- =====================================================
-- 2. ADMINS
-- =====================================================

CREATE TABLE admins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX uq_admins_email
ON admins (LOWER(email));


-- =====================================================
-- 3. PROVIDERS
-- =====================================================

CREATE TABLE providers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    phone_no VARCHAR(25),
    address TEXT,
    profile_pic_path TEXT,
    bio TEXT
);

CREATE UNIQUE INDEX uq_providers_email
ON providers (LOWER(email));


-- =====================================================
-- 4. SESSIONS
-- =====================================================

CREATE TABLE sessions (
    session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    customer_id UUID REFERENCES customers(id),
    provider_id UUID REFERENCES providers(id),
    admin_id UUID REFERENCES admins(id),

    refresh_token_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,

    -- A session must belong to exactly one account type.
    CHECK (
        num_nonnulls(customer_id, provider_id, admin_id) = 1
    )
);


-- =====================================================
-- 5. CATEGORIES
-- =====================================================

CREATE TABLE categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


-- =====================================================
-- 6. SERVICES
-- =====================================================

CREATE TABLE services (
    service_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    provider_id UUID NOT NULL REFERENCES providers(id),
    category_id UUID NOT NULL REFERENCES categories(id),

    service_name VARCHAR(150) NOT NULL,
    description TEXT,
    price NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    included_details TEXT,
    excluded_details TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE
);


-- =====================================================
-- 7. PORTFOLIO
-- =====================================================

CREATE TABLE portfolio (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    service_id UUID NOT NULL
        REFERENCES services(service_id),

    added_date TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    file_location TEXT NOT NULL
);


-- =====================================================
-- 8. BOOKINGS
-- =====================================================

CREATE TABLE bookings (
    booking_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    customer_id UUID NOT NULL REFERENCES customers(id),
    provider_id UUID NOT NULL REFERENCES providers(id),

    appointment_at TIMESTAMPTZ NOT NULL,
    service_address TEXT NOT NULL,

    platform_fee NUMERIC(10,2) NOT NULL DEFAULT 0
        CHECK (platform_fee >= 0),

    tax_amount NUMERIC(10,2) NOT NULL DEFAULT 0
        CHECK (tax_amount >= 0),

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (
            status IN (
                'pending',
                'accepted',
                'declined',
                'cancelled'
            )
        ),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- =====================================================
-- 9. BOOKING ITEMS
-- =====================================================

CREATE TABLE booking_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    booking_id UUID NOT NULL
        REFERENCES bookings(booking_id),

    service_id UUID NOT NULL
        REFERENCES services(service_id),

    agreed_price NUMERIC(10,2) NOT NULL
        CHECK (agreed_price >= 0),

    problem_description TEXT NOT NULL,

    attachment_paths TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],

    -- A service cannot be added twice to the same booking.
    UNIQUE (booking_id, service_id)
);


-- =====================================================
-- 10. BOOKING STATUS HISTORY
-- =====================================================

CREATE TABLE booking_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    booking_id UUID NOT NULL
        REFERENCES bookings(booking_id),

    status VARCHAR(20) NOT NULL
        CHECK (
            status IN (
                'pending',
                'accepted',
                'declined',
                'cancelled'
            )
        ),

    -- TRUE = Customer, FALSE = Provider
    changed_by_customer BOOLEAN NOT NULL,

    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    reason TEXT,

    -- Declining and cancellation require a reason.
    CHECK (
        status NOT IN ('declined', 'cancelled')
        OR (
            reason IS NOT NULL
            AND LENGTH(TRIM(reason)) > 0
        )
    )
);


-- =====================================================
-- INDEXES FOR FOREIGN KEY LOOKUPS
-- =====================================================

CREATE INDEX idx_sessions_customer
ON sessions(customer_id);

CREATE INDEX idx_sessions_provider
ON sessions(provider_id);

CREATE INDEX idx_sessions_admin
ON sessions(admin_id);

CREATE INDEX idx_services_provider
ON services(provider_id);

CREATE INDEX idx_services_category
ON services(category_id);

CREATE INDEX idx_portfolio_service
ON portfolio(service_id);

CREATE INDEX idx_bookings_customer
ON bookings(customer_id);

CREATE INDEX idx_bookings_provider
ON bookings(provider_id);

CREATE INDEX idx_booking_items_service
ON booking_items(service_id);

CREATE INDEX idx_booking_status_history_booking
ON booking_status_history(booking_id);


-- =====================================================
-- MIGRATION COMPLETED
-- =====================================================

COMMIT;
