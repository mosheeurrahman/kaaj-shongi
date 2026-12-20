BEGIN;
SET LOCAL lock_timeout = '5s';

-- Each submission owns immutable object references. A resubmission creates another row.
CREATE TABLE provider_verifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id UUID NOT NULL REFERENCES providers(id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','revoked')),
    identity_path TEXT NOT NULL CHECK (length(btrim(identity_path)) > 0),
    certificate_path TEXT NOT NULL CHECK (length(btrim(certificate_path)) > 0),
    trade_license_path TEXT CHECK (length(btrim(trade_license_path)) > 0),
    eligibility JSONB NOT NULL CHECK (jsonb_typeof(eligibility) = 'object'),
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    reviewed_at TIMESTAMPTZ,
    reviewed_by UUID REFERENCES admins(id),
    revoked_at TIMESTAMPTZ,
    revoked_by UUID REFERENCES admins(id),
    reason TEXT CHECK (length(btrim(reason)) BETWEEN 1 AND 1000),
    history JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(history) = 'array'),
    UNIQUE (id, provider_id),
    CHECK ((status = 'pending') = (reviewed_at IS NULL)),
    CHECK ((reviewed_at IS NULL) = (reviewed_by IS NULL)),
    CHECK ((status = 'revoked') = (revoked_at IS NOT NULL)),
    CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
    CHECK (status NOT IN ('rejected','revoked') OR reason IS NOT NULL),
    CHECK (reviewed_at >= submitted_at AND revoked_at >= reviewed_at)
);
CREATE UNIQUE INDEX provider_one_open_verification ON provider_verifications(provider_id)
    WHERE status IN ('pending','approved');
CREATE INDEX verification_queue ON provider_verifications(status, submitted_at DESC);
CREATE INDEX verification_history ON provider_verifications(provider_id, submitted_at DESC);

-- The UUID doubles as the Stripe creation idempotency key. Every renewal is a new row.
CREATE TABLE provider_subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id UUID NOT NULL REFERENCES providers(id),
    verification_id UUID NOT NULL,
    FOREIGN KEY (verification_id, provider_id) REFERENCES provider_verifications(id, provider_id),
    amount_poisha BIGINT NOT NULL DEFAULT 20000 CHECK (amount_poisha = 20000),
    currency TEXT NOT NULL DEFAULT 'bdt' CHECK (currency = 'bdt'),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','paid','cancelled','expired','failed','review')),
    stripe_checkout_session_id TEXT UNIQUE CHECK (left(stripe_checkout_session_id,8) = 'cs_test_'),
    stripe_payment_intent_id TEXT UNIQUE CHECK (left(stripe_payment_intent_id,3) = 'pi_'),
    stripe_event_id TEXT UNIQUE REFERENCES stripe_webhook_events(stripe_event_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    paid_at TIMESTAMPTZ,
    valid_from TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,
    last_error TEXT,
    history JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(history) = 'array'),
    CHECK (status IN ('paid','review') OR paid_at IS NULL),
    CHECK (status <> 'paid' OR (paid_at IS NOT NULL AND stripe_checkout_session_id IS NOT NULL
        AND stripe_payment_intent_id IS NOT NULL AND stripe_event_id IS NOT NULL)),
    CHECK ((status = 'paid') = (valid_from IS NOT NULL)),
    CHECK ((valid_from IS NULL) = (valid_until IS NULL)),
    CHECK (valid_from >= paid_at AND valid_until = valid_from + INTERVAL '720 hours')
);
CREATE UNIQUE INDEX provider_one_pending_subscription ON provider_subscriptions(provider_id)
    WHERE status = 'pending';
CREATE INDEX subscription_terms ON provider_subscriptions(verification_id, valid_until DESC) WHERE status = 'paid';
CREATE INDEX subscription_history ON provider_subscriptions(provider_id, created_at DESC);

-- Keep ratings and jobs separate to avoid multiplying counts by services or renewals.
CREATE VIEW provider_verification_metrics AS
SELECT p.id AS provider_id, COALESCE(r.average_rating,0) AS average_rating,
       COALESCE(r.review_count,0) AS review_count, COALESCE(j.completed_jobs,0) AS completed_jobs,
       COALESCE(terms.active,FALSE) AS is_verified, terms.valid_until
FROM providers p
LEFT JOIN (
    SELECT r.provider_id, avg(r.rating) AS average_rating, count(*)::int AS review_count
    FROM reviews r JOIN bookings b USING (booking_id,provider_id,customer_id)
    WHERE b.status='completed' GROUP BY r.provider_id
) r ON r.provider_id=p.id
LEFT JOIN (
    SELECT b.provider_id,count(DISTINCT b.booking_id)::int AS completed_jobs
    FROM confirmed_booking_finances f
    JOIN bookings b ON b.booking_id=f.booking_id
    JOIN payments pay ON pay.id=f.payment_id
    WHERE pay.status IN ('paid','partially_refunded') AND pay.total_amount_poisha > f.refund_poisha
    GROUP BY b.provider_id
) j ON j.provider_id=p.id
LEFT JOIN (
    SELECT v.provider_id, max(s.valid_until) AS valid_until,
           bool_or(s.valid_from <= statement_timestamp() AND statement_timestamp() < s.valid_until) AS active
    FROM provider_verifications v JOIN provider_subscriptions s ON s.verification_id=v.id
    WHERE v.status='approved' AND s.status='paid' GROUP BY v.provider_id
) terms ON terms.provider_id=p.id;

COMMIT;
