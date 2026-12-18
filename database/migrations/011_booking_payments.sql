BEGIN;

-- One payment per booking. Amounts for Bangladeshi taka are stored in whole poisha.
CREATE TABLE payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID NOT NULL UNIQUE REFERENCES bookings(booking_id),
    status TEXT NOT NULL DEFAULT 'unpaid'
        CHECK (status IN ('unpaid', 'pending', 'paid', 'refunded')),
    currency VARCHAR(3) NOT NULL CHECK (currency ~ '^[a-z]{3}$'),
    service_subtotal_poisha BIGINT NOT NULL CHECK (service_subtotal_poisha >= 0),
    platform_fee_poisha BIGINT NOT NULL CHECK (platform_fee_poisha >= 0),
    tax_amount_poisha BIGINT NOT NULL CHECK (tax_amount_poisha >= 0),
    total_amount_poisha BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (total_amount_poisha = service_subtotal_poisha + platform_fee_poisha + tax_amount_poisha)
);

-- A request records the review decision separately from the Stripe refund attempt.
CREATE TABLE refund_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id UUID NOT NULL REFERENCES payments(id),
    customer_id UUID NOT NULL REFERENCES customers(id),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'processing', 'succeeded', 'failed')),
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    review_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (id, payment_id),
    CHECK (
        (status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)
        OR (status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    )
);

CREATE INDEX idx_refund_requests_payment ON refund_requests (payment_id, created_at DESC);

-- Only one full refund request can be active or completed for the same payment.
CREATE UNIQUE INDEX uq_refund_requests_active_or_succeeded
    ON refund_requests (payment_id)
    WHERE status IN ('pending', 'approved', 'processing', 'succeeded');

-- Every Checkout attempt or Stripe refund gets a separate row for transaction history.
CREATE TABLE transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id UUID NOT NULL REFERENCES payments(id),
    refund_request_id UUID,
    kind TEXT NOT NULL CHECK (kind IN ('checkout', 'refund')),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'succeeded', 'failed', 'cancelled', 'expired')),
    currency VARCHAR(3) NOT NULL CHECK (currency ~ '^[a-z]{3}$'),
    amount_poisha BIGINT NOT NULL CHECK (amount_poisha > 0),
    stripe_checkout_session_id TEXT UNIQUE,
    stripe_payment_intent_id TEXT UNIQUE,
    stripe_refund_id TEXT UNIQUE,
    last_error_code TEXT,
    last_error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (refund_request_id, payment_id) REFERENCES refund_requests(id, payment_id),
    CHECK (
        (kind = 'checkout' AND refund_request_id IS NULL AND stripe_refund_id IS NULL)
        OR (kind = 'refund' AND refund_request_id IS NOT NULL
            AND stripe_checkout_session_id IS NULL AND stripe_payment_intent_id IS NULL)
    )
);

CREATE INDEX idx_transactions_payment ON transactions (payment_id, created_at DESC);

-- Failed, cancelled, and expired attempts stay in history while a new attempt can start.
CREATE UNIQUE INDEX uq_transactions_active_or_succeeded_checkout
    ON transactions (payment_id)
    WHERE kind = 'checkout' AND status IN ('pending', 'succeeded');

CREATE UNIQUE INDEX uq_transactions_active_or_succeeded_refund
    ON transactions (refund_request_id)
    WHERE kind = 'refund' AND status IN ('pending', 'succeeded');

-- A unique Stripe event ID lets the webhook handler safely recognize a redelivery.
CREATE TABLE stripe_webhook_events (
    stripe_event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE payment_status_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    payment_id UUID NOT NULL REFERENCES payments(id),
    previous_status TEXT NOT NULL,
    new_status TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('checkout', 'stripe', 'operator', 'system')),
    stripe_event_id TEXT REFERENCES stripe_webhook_events(stripe_event_id),
    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (
        (previous_status = 'unpaid' AND new_status = 'pending')
        OR (previous_status = 'pending' AND new_status IN ('unpaid', 'paid'))
        OR (previous_status = 'paid' AND new_status = 'refunded')
    )
);

CREATE INDEX idx_payment_status_history_payment ON payment_status_history (payment_id, id);

COMMIT;
