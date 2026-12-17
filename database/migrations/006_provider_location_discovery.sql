
-- =====================================================
-- KAAJSHONGI
-- MODULE 2: LOCATION-BASED PROVIDER DISCOVERY
-- Migration 006
-- =====================================================

BEGIN;

-- Provider's shop / service location
ALTER TABLE providers
ADD COLUMN latitude DOUBLE PRECISION,
ADD COLUMN longitude DOUBLE PRECISION;

-- Customer's preferred service location
ALTER TABLE customers
ADD COLUMN latitude DOUBLE PRECISION,
ADD COLUMN longitude DOUBLE PRECISION;

-- Validate provider coordinates
ALTER TABLE providers
ADD CONSTRAINT chk_providers_coordinates
CHECK (
    (latitude IS NULL AND longitude IS NULL)
    OR
    (
        latitude BETWEEN -90 AND 90
        AND longitude BETWEEN -180 AND 180
    )
);

-- Validate customer coordinates
ALTER TABLE customers
ADD CONSTRAINT chk_customers_coordinates
CHECK (
    (latitude IS NULL AND longitude IS NULL)
    OR
    (
        latitude BETWEEN -90 AND 90
        AND longitude BETWEEN -180 AND 180
    )
);

COMMIT;
