-- =====================================================
-- KAAJSHONGI
-- MODULE 2: FEATURE 2.1 - CALENDAR SYNCHRONIZATION
-- Member 4 (Fuad)
-- =====================================================

BEGIN;

CREATE TABLE IF NOT EXISTS calendar_connections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_type VARCHAR(20) NOT NULL CHECK (account_type IN ('customer', 'provider')),
    account_id UUID NOT NULL,
    google_email VARCHAR(255) NOT NULL,
    access_token TEXT NOT NULL,
    refresh_token TEXT,
    token_expires_at TIMESTAMPTZ,
    calendar_id VARCHAR(255) NOT NULL DEFAULT 'primary',
    connected_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (account_type, account_id)
);

CREATE TABLE IF NOT EXISTS calendar_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID NOT NULL,
    account_type VARCHAR(20) NOT NULL CHECK (account_type IN ('customer', 'provider')),
    account_id UUID NOT NULL,
    google_event_id TEXT NOT NULL,
    sync_status VARCHAR(30) NOT NULL DEFAULT 'synced',
    last_synced_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (booking_id, account_type, account_id)
);

CREATE INDEX IF NOT EXISTS idx_calendar_connections_account
    ON calendar_connections (account_type, account_id);

CREATE INDEX IF NOT EXISTS idx_calendar_events_booking
    ON calendar_events (booking_id);

CREATE INDEX IF NOT EXISTS idx_calendar_events_account
    ON calendar_events (account_type, account_id);

COMMIT;
