-- KaajShongi | Module 3.4 | OTP-based completion and dispute management
-- Migration 010: follows the existing migrations 001 through 009.
-- Requires PostgreSQL 13+ and the existing public UUID-based Module 1/2 tables.
-- Run on an isolated Neon branch first. This migration is intentionally not
-- idempotent: an existing object with the same name must be reviewed, not ignored.
-- No existing row data or payment structures are modified.
-- Includes the successful shared lifecycle compatibility changes.
-- Already applied in two steps on the shared Neon database; do not rerun there.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Fail closed if the expected shared schema is not present.
DO $preflight$
DECLARE
    missing_columns TEXT;
BEGIN
    SELECT string_agg(expected.table_name || '.' || expected.column_name, ', ')
      INTO missing_columns
    FROM (
        VALUES
            ('bookings', 'booking_id'),
            ('bookings', 'customer_id'),
            ('bookings', 'provider_id'),
            ('customers', 'id'),
            ('providers', 'id'),
            ('admins', 'id')
    ) AS expected(table_name, column_name)
    WHERE NOT EXISTS (
        SELECT 1
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'public'
          AND c.table_name = expected.table_name
          AND c.column_name = expected.column_name
          AND c.udt_name = 'uuid'
          AND c.is_nullable = 'NO'
    );

    IF missing_columns IS NOT NULL THEN
        RAISE EXCEPTION 'Module 3.4 requires these NOT NULL UUID columns: %', missing_columns;
    END IF;
END;
$preflight$;

-- Purpose and state types are scoped to this module's tables.
CREATE TYPE public.otp_type AS ENUM (
    'booking_completion',
    'email_verification',
    'password_reset',
    'login_verification',
    'email_change'
);

CREATE TYPE public.otp_user_role AS ENUM (
    'customer', 'provider', 'admin'
);

CREATE TYPE public.otp_status AS ENUM (
    'active', 'blocked', 'verified', 'expired', 'replaced', 'invalidated'
);

CREATE TYPE public.otp_delivery_status AS ENUM (
    'pending', 'sent', 'failed', 'unknown'
);

CREATE TYPE public.booking_dispute_status AS ENUM (
    'pending', 'under_review', 'resolved', 'rejected'
);

CREATE TYPE public.booking_dispute_resolution AS ENUM (
    'resume_completion',
    'rework_required',
    'refund_referral',
    'dismissed'
);

-- Additive only. This key permits composite foreign keys to verify that
-- completion and dispute records refer to the real booking participants.
CREATE UNIQUE INDEX uq_bookings_completion_participants
    ON public.bookings (booking_id, customer_id, provider_id);

CREATE TABLE public.otps (
    otp_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    type public.otp_type NOT NULL,
    booking_id UUID,
    user_id UUID NOT NULL,
    user_role public.otp_user_role NOT NULL,

    -- Generated projections enforce real foreign keys for the existing
    -- separate role-specific account tables. Never set them in INSERTs.
    recipient_customer_id UUID GENERATED ALWAYS AS (
        CASE WHEN user_role = 'customer' THEN user_id END
    ) STORED,
    recipient_provider_id UUID GENERATED ALWAYS AS (
        CASE WHEN user_role = 'provider' THEN user_id END
    ) STORED,
    recipient_admin_id UUID GENERATED ALWAYS AS (
        CASE WHEN user_role = 'admin' THEN user_id END
    ) STORED,

    recipient_email VARCHAR(255) NOT NULL,
    otp_hash TEXT NOT NULL,
    hash_key_version SMALLINT NOT NULL DEFAULT 1,
    status public.otp_status NOT NULL DEFAULT 'active',
    otp_count INTEGER NOT NULL DEFAULT 1,
    resend_count INTEGER NOT NULL DEFAULT 0,
    wrong_attempt_count INTEGER NOT NULL DEFAULT 0,
    previous_otp_id UUID,
    requested_by_provider_id UUID,
    verified_by_provider_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    last_attempted_at TIMESTAMPTZ,
    blocked_at TIMESTAMPTZ,
    blocked_until TIMESTAMPTZ,
    verified_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ,
    delivery_status public.otp_delivery_status NOT NULL DEFAULT 'pending',
    delivery_message_id TEXT,
    sent_at TIMESTAMPTZ,
    attempt_history JSONB NOT NULL DEFAULT '[]'::jsonb,

    CONSTRAINT fk_otps_booking FOREIGN KEY (booking_id)
        REFERENCES public.bookings (booking_id),
    CONSTRAINT fk_otps_recipient_customer FOREIGN KEY (recipient_customer_id)
        REFERENCES public.customers (id),
    CONSTRAINT fk_otps_recipient_provider FOREIGN KEY (recipient_provider_id)
        REFERENCES public.providers (id),
    CONSTRAINT fk_otps_recipient_admin FOREIGN KEY (recipient_admin_id)
        REFERENCES public.admins (id),
    CONSTRAINT fk_otps_booking_participants
        FOREIGN KEY (booking_id, user_id, requested_by_provider_id)
        REFERENCES public.bookings (booking_id, customer_id, provider_id),
    CONSTRAINT fk_otps_verified_provider FOREIGN KEY (verified_by_provider_id)
        REFERENCES public.providers (id),
    CONSTRAINT fk_otps_previous FOREIGN KEY (previous_otp_id)
        REFERENCES public.otps (otp_id),

    CONSTRAINT ck_otps_scope CHECK (
        (
            type = 'booking_completion'
            AND booking_id IS NOT NULL
            AND user_role = 'customer'
            AND requested_by_provider_id IS NOT NULL
        ) OR (
            type <> 'booking_completion'
            AND booking_id IS NULL
            AND requested_by_provider_id IS NULL
            AND verified_by_provider_id IS NULL
        )
    ),
    CONSTRAINT ck_otps_recipient_email CHECK (
        length(btrim(recipient_email)) > 0
    ),
    -- HMAC-SHA256 encoded as 64 lowercase hexadecimal characters.
    CONSTRAINT ck_otps_hash CHECK (
        otp_hash ~ '^[0-9a-f]{64}$' AND hash_key_version > 0
    ),
    CONSTRAINT ck_otps_counts CHECK (
        otp_count >= 1 AND resend_count >= 0 AND wrong_attempt_count >= 0
    ),
    CONSTRAINT ck_otps_previous CHECK (
        previous_otp_id IS NULL OR previous_otp_id <> otp_id
    ),
    CONSTRAINT ck_otps_lifetime CHECK (
        isfinite(created_at) AND isfinite(expires_at) AND expires_at > created_at
    ),
    CONSTRAINT ck_otps_soft_deletion CHECK (
        (
            status IN ('active', 'blocked') AND deleted_at IS NULL
        ) OR (
            status IN ('verified', 'expired', 'replaced', 'invalidated')
            AND deleted_at IS NOT NULL AND isfinite(deleted_at)
            AND deleted_at >= created_at
        )
    ),
    CONSTRAINT ck_otps_last_attempt CHECK (
        last_attempted_at IS NULL OR (
            isfinite(last_attempted_at) AND last_attempted_at >= created_at
            AND (deleted_at IS NULL OR last_attempted_at <= deleted_at)
        )
    ),
    CONSTRAINT ck_otps_block_times CHECK (
        (blocked_at IS NULL AND blocked_until IS NULL)
        OR (
            blocked_at IS NOT NULL AND blocked_until IS NOT NULL
            AND isfinite(blocked_at) AND isfinite(blocked_until)
            AND blocked_at >= created_at AND blocked_until > blocked_at
            AND (deleted_at IS NULL OR blocked_at <= deleted_at)
        )
    ),
    CONSTRAINT ck_otps_block_status CHECK (
        (status = 'blocked' AND blocked_at IS NOT NULL)
        OR (
            status <> 'blocked'
            AND (blocked_at IS NULL OR status IN ('expired', 'invalidated'))
        )
    ),
    CONSTRAINT ck_otps_verification CHECK (
        (
            status = 'verified' AND verified_at IS NOT NULL
            AND isfinite(verified_at)
            AND verified_at >= created_at AND verified_at < expires_at
            AND verified_at <= deleted_at
            AND delivery_status IN ('sent', 'unknown')
            AND (
                type <> 'booking_completion'
                OR (
                    verified_by_provider_id IS NOT NULL
                    AND verified_by_provider_id = requested_by_provider_id
                )
            )
        ) OR (
            status <> 'verified'
            AND verified_at IS NULL AND verified_by_provider_id IS NULL
        )
    ),
    CONSTRAINT ck_otps_delivery CHECK (
        (
            delivery_status = 'sent'
            AND sent_at IS NOT NULL AND isfinite(sent_at)
            AND sent_at >= created_at
        ) OR (
            delivery_status <> 'sent' AND sent_at IS NULL
        )
    ),
    CONSTRAINT ck_otps_attempt_history CHECK (
        jsonb_typeof(attempt_history) = 'array'
    )
);

-- Only one current OTP for a booking. Expiry is evaluated by the service;
-- rows must be retired in the same transaction before issuing a replacement.
CREATE UNIQUE INDEX uq_otps_current_booking
    ON public.otps (booking_id)
    WHERE booking_id IS NOT NULL AND deleted_at IS NULL
      AND status IN ('active', 'blocked');

-- Separate namespace for future account-level OTPs.
CREATE UNIQUE INDEX uq_otps_current_user_type
    ON public.otps (user_role, user_id, type)
    WHERE booking_id IS NULL AND deleted_at IS NULL
      AND status IN ('active', 'blocked');

-- A booking can have only one successful completion verification, even though
-- verified OTPs are logically deleted. Do not include deleted_at here.
CREATE UNIQUE INDEX uq_otps_verified_booking
    ON public.otps (booking_id)
    WHERE type = 'booking_completion' AND status = 'verified';

-- One replacement per predecessor. The service enforces same scope/identity
-- and forward chronology, and locks the owning booking/account first.
CREATE UNIQUE INDEX uq_otps_previous
    ON public.otps (previous_otp_id) WHERE previous_otp_id IS NOT NULL;

CREATE INDEX idx_otps_booking_history
    ON public.otps (booking_id, created_at DESC);
CREATE INDEX idx_otps_user_history
    ON public.otps (user_role, user_id, type, created_at DESC);
CREATE INDEX idx_otps_recipient_customer
    ON public.otps (recipient_customer_id) WHERE recipient_customer_id IS NOT NULL;
CREATE INDEX idx_otps_recipient_provider
    ON public.otps (recipient_provider_id) WHERE recipient_provider_id IS NOT NULL;
CREATE INDEX idx_otps_recipient_admin
    ON public.otps (recipient_admin_id) WHERE recipient_admin_id IS NOT NULL;
CREATE INDEX idx_otps_verified_provider
    ON public.otps (verified_by_provider_id) WHERE verified_by_provider_id IS NOT NULL;

COMMENT ON TABLE public.otps IS
    'One row per issued OTP. Retain history by soft deletion. Application handles time-based rules and privileged state transitions.';
COMMENT ON COLUMN public.otps.otp_hash IS
    'Keyed HMAC-SHA256, bound to OTP identity and purpose. Never store plaintext.';
COMMENT ON COLUMN public.otps.delivery_status IS
    'sent means the email API accepted the message, not guaranteed inbox delivery.';
COMMENT ON COLUMN public.otps.attempt_history IS
    'Append structured events with timestamps, actor and outcome. Never include the OTP or secrets.';

CREATE TABLE public.booking_disputes (
    dispute_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    provider_id UUID NOT NULL,
    description TEXT NOT NULL,
    attachment_paths TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    status public.booking_dispute_status NOT NULL DEFAULT 'pending',
    reviewed_by_admin_id UUID,
    review_started_at TIMESTAMPTZ,
    resolution public.booking_dispute_resolution,
    resolution_note TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    history JSONB NOT NULL DEFAULT '[]'::jsonb,

    CONSTRAINT fk_booking_disputes_participants
        FOREIGN KEY (booking_id, customer_id, provider_id)
        REFERENCES public.bookings (booking_id, customer_id, provider_id),
    CONSTRAINT fk_booking_disputes_admin FOREIGN KEY (reviewed_by_admin_id)
        REFERENCES public.admins (id),
    CONSTRAINT ck_booking_disputes_description CHECK (
        length(btrim(description)) > 0
    ),
    CONSTRAINT ck_booking_disputes_attachments CHECK (
        coalesce(array_ndims(attachment_paths), 1) = 1
        AND array_position(attachment_paths, NULL) IS NULL
    ),
    CONSTRAINT ck_booking_disputes_times CHECK (
        isfinite(created_at) AND isfinite(updated_at)
        AND updated_at >= created_at
        AND (
            review_started_at IS NULL OR (
                isfinite(review_started_at) AND review_started_at >= created_at
                AND review_started_at <= updated_at
            )
        )
        AND (
            resolved_at IS NULL OR (
                isfinite(resolved_at) AND review_started_at IS NOT NULL
                AND resolved_at >= review_started_at AND resolved_at <= updated_at
            )
        )
    ),
    CONSTRAINT ck_booking_disputes_review CHECK (
        (
            status = 'pending'
            AND reviewed_by_admin_id IS NULL AND review_started_at IS NULL
            AND resolution IS NULL AND resolution_note IS NULL AND resolved_at IS NULL
        ) OR (
            status = 'under_review'
            AND reviewed_by_admin_id IS NOT NULL AND review_started_at IS NOT NULL
            AND resolution IS NULL AND resolved_at IS NULL
        ) OR (
            status IN ('resolved', 'rejected')
            AND reviewed_by_admin_id IS NOT NULL AND review_started_at IS NOT NULL
            AND resolution IS NOT NULL AND resolved_at IS NOT NULL
            AND resolution_note IS NOT NULL AND length(btrim(resolution_note)) > 0
            AND (
                (status = 'rejected' AND resolution = 'dismissed')
                OR (status = 'resolved' AND resolution <> 'dismissed')
            )
        )
    ),
    CONSTRAINT ck_booking_disputes_history CHECK (
        jsonb_typeof(history) = 'array'
    )
);

CREATE UNIQUE INDEX uq_booking_disputes_open_booking
    ON public.booking_disputes (booking_id)
    WHERE status IN ('pending', 'under_review');
CREATE INDEX idx_booking_disputes_booking_history
    ON public.booking_disputes (booking_id, created_at DESC);
CREATE INDEX idx_booking_disputes_customer
    ON public.booking_disputes (customer_id, created_at DESC);
CREATE INDEX idx_booking_disputes_provider
    ON public.booking_disputes (provider_id, created_at DESC);
CREATE INDEX idx_booking_disputes_review_queue
    ON public.booking_disputes (status, created_at)
    WHERE status IN ('pending', 'under_review');
CREATE INDEX idx_booking_disputes_admin
    ON public.booking_disputes (reviewed_by_admin_id)
    WHERE reviewed_by_admin_id IS NOT NULL;

-- Keep updated_at consistent for all writes; use wall-clock time after locks.
CREATE FUNCTION public.set_booking_dispute_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at := GREATEST(clock_timestamp(), OLD.updated_at);
    RETURN NEW;
END;
$fn$;

CREATE TRIGGER trg_booking_disputes_updated_at
    BEFORE UPDATE ON public.booking_disputes
    FOR EACH ROW EXECUTE FUNCTION public.set_booking_dispute_updated_at();

COMMENT ON TABLE public.booking_disputes IS
    'Customer completion disputes with administrative resolution. No payment mutations or automatic completion.';
COMMENT ON COLUMN public.booking_disputes.attachment_paths IS
    'Private storage object paths. Generate authorized signed URLs on read.';
COMMENT ON COLUMN public.booking_disputes.resolution IS
    'refund_referral is an administrative outcome, never evidence of a successful refund.';

-- The service must lock the booking before generation, verification, dispute
-- submission or resolution. Validate paid + awaiting_otp and
-- absence of unresolved disputes before verification. Consume OTP, update
-- bookings and write shared booking_status_history in a single transaction.
-- Do not release reserved slots when lifecycle statuses are introduced.
-- No triggers automatically complete bookings or process payments.


-- Shared Module 3 lifecycle: use the short persisted status awaiting_otp
-- (displayed as Awaiting OTP Verification). It fits the existing VARCHAR(20)
-- columns, so the service_activities view and column types remain unchanged.
-- This is the same schema-only change already run successfully on Neon.

ALTER TABLE public.bookings
DROP CONSTRAINT bookings_status_check,
ADD CONSTRAINT bookings_status_check
CHECK (status IN (
    'pending',
    'accepted',
    'on_the_way',
    'in_progress',
    'awaiting_otp',
    'completed',
    'declined',
    'cancelled'
));

ALTER TABLE public.booking_status_history
DROP CONSTRAINT booking_status_history_status_check,
ADD CONSTRAINT booking_status_history_status_check
CHECK (status IN (
    'pending',
    'accepted',
    'on_the_way',
    'in_progress',
    'awaiting_otp',
    'completed',
    'declined',
    'cancelled'
));

ALTER TABLE public.booking_status_history
DROP CONSTRAINT booking_status_history_previous_status_check,
ADD CONSTRAINT booking_status_history_previous_status_check
CHECK (previous_status IS NULL OR previous_status IN (
    'pending',
    'accepted',
    'on_the_way',
    'in_progress',
    'awaiting_otp',
    'completed',
    'declined',
    'cancelled'
));

DROP INDEX public.idx_bookings_provider_schedule;

CREATE INDEX idx_bookings_provider_schedule
ON public.bookings (provider_id, appointment_date)
WHERE status IN (
    'pending',
    'accepted',
    'on_the_way',
    'in_progress',
    'awaiting_otp',
    'completed'
);

-- Backend scheduling queries and lifecycle transitions must also use the
-- expanded reservation statuses; a partial index alone does not enforce them.

COMMIT;
