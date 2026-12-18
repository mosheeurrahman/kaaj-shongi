BEGIN;

CREATE TABLE provider_earnings (
    booking_id UUID PRIMARY KEY REFERENCES bookings(booking_id),
    payment_id UUID NOT NULL UNIQUE REFERENCES payments(id),
    checkout_transaction_id UUID NOT NULL UNIQUE REFERENCES transactions(id),
    provider_id UUID NOT NULL REFERENCES providers(id),
    currency TEXT NOT NULL CHECK (currency = 'bdt'),
    completed_at TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ NOT NULL CHECK (paid_at >= completed_at),
    gross_poisha BIGINT NOT NULL CHECK (gross_poisha >= 0),
    commission_bps INTEGER NOT NULL CHECK (commission_bps BETWEEN 0 AND 10000),
    commission_poisha BIGINT NOT NULL CHECK (commission_poisha BETWEEN 0 AND gross_poisha)
);

CREATE INDEX idx_provider_earnings_history
    ON provider_earnings (provider_id, paid_at DESC, booking_id DESC);

CREATE TABLE provider_earning_categories (
    booking_id UUID NOT NULL REFERENCES provider_earnings(booking_id),
    category_id UUID NOT NULL REFERENCES categories(id),
    category_name TEXT NOT NULL,
    gross_poisha BIGINT NOT NULL CHECK (gross_poisha >= 0),
    commission_poisha BIGINT NOT NULL CHECK (commission_poisha BETWEEN 0 AND gross_poisha),
    PRIMARY KEY (booking_id, category_id)
);

-- The existing refund flow supports one successful full refund per payment.
-- Store the reversal event separately and derive its amounts from the frozen earning.
CREATE TABLE provider_earning_refunds (
    booking_id UUID PRIMARY KEY REFERENCES provider_earnings(booking_id),
    refund_transaction_id UUID NOT NULL UNIQUE REFERENCES transactions(id),
    refunded_at TIMESTAMPTZ NOT NULL
);

-- A NULL payment ID is used for the migration backfill. The API passes a single ID
-- inside the same booking transaction that validates and confirms its checkout.
CREATE FUNCTION record_provider_earnings(target_payment_id UUID, rate_bps INTEGER)
RETURNS VOID LANGUAGE SQL AS $$
    WITH new_earnings AS (
        INSERT INTO provider_earnings (
            booking_id, payment_id, checkout_transaction_id, provider_id, currency,
            completed_at, paid_at, gross_poisha, commission_bps, commission_poisha
        )
        SELECT b.booking_id, p.id, t.id, b.provider_id, p.currency,
               COALESCE(execution.completed_at, otp.verified_at), GREATEST(t.updated_at, ph.changed_at),
               p.service_subtotal_poisha, rate_bps,
               round(p.service_subtotal_poisha::numeric * rate_bps / 10000)::bigint
        FROM payments p
        JOIN bookings b ON b.booking_id = p.booking_id AND b.status = 'completed'
        JOIN public.otps otp ON otp.booking_id = b.booking_id
             AND otp.type = 'booking_completion' AND otp.status = 'verified'
        LEFT JOIN service_execution_records execution ON execution.booking_id = b.booking_id
        JOIN transactions t ON t.payment_id = p.id AND t.kind = 'checkout' AND t.status = 'succeeded'
             AND t.currency = p.currency AND t.amount_poisha = p.total_amount_poisha
             AND t.stripe_checkout_session_id LIKE 'cs!_test!_%' ESCAPE '!'
             AND t.stripe_payment_intent_id IS NOT NULL AND t.last_error_code IS NULL
        JOIN payment_status_history ph ON ph.payment_id = p.id AND ph.new_status = 'paid'
             AND ph.source = 'stripe' AND ph.stripe_event_id IS NOT NULL
        WHERE (target_payment_id IS NULL OR p.id = target_payment_id)
          AND p.status IN ('paid', 'refunded') AND p.currency = 'bdt'
        ON CONFLICT (booking_id) DO NOTHING
        RETURNING booking_id, gross_poisha, commission_poisha
    ), category_weights AS (
        SELECT e.booking_id, c.id AS category_id, c.name AS category_name,
               e.gross_poisha, e.commission_poisha,
               sum(bi.agreed_price * cardinality(b.slot_numbers)) AS agreed_subtotal
        FROM new_earnings e
        JOIN bookings b USING (booking_id)
        JOIN booking_items bi USING (booking_id)
        JOIN services s ON s.service_id = bi.service_id
        JOIN categories c ON c.id = s.category_id
        GROUP BY e.booking_id, c.id, c.name, e.gross_poisha, e.commission_poisha
    ), running_weights AS (
        SELECT *,
               sum(agreed_subtotal) OVER (PARTITION BY booking_id ORDER BY category_id) AS running_weight,
               sum(agreed_subtotal) OVER (PARTITION BY booking_id) AS total_weight
        FROM category_weights
    ), gross_boundaries AS (
        -- Round cumulative shares and subtract adjacent boundaries so every poisha
        -- is assigned. For a zero-priced booking all category amounts are zero.
        SELECT booking_id, category_id, category_name, gross_poisha, commission_poisha,
               COALESCE(round(gross_poisha * running_weight / NULLIF(total_weight, 0)), 0) AS gross_through
        FROM running_weights
    ), commission_boundaries AS (
        SELECT *, COALESCE(round(commission_poisha * gross_through / NULLIF(gross_poisha, 0)), 0)
                  AS commission_through
        FROM gross_boundaries
    )
    INSERT INTO provider_earning_categories (booking_id, category_id, category_name, gross_poisha, commission_poisha)
    SELECT booking_id, category_id, category_name,
           (gross_through - lag(gross_through, 1, 0::numeric) OVER category_order)::bigint,
           (commission_through - lag(commission_through, 1, 0::numeric) OVER category_order)::bigint
    FROM commission_boundaries
    WINDOW category_order AS (PARTITION BY booking_id ORDER BY category_id);
$$;

CREATE FUNCTION record_provider_earning_refunds(target_payment_id UUID)
RETURNS VOID LANGUAGE SQL AS $$
    INSERT INTO provider_earning_refunds (booking_id, refund_transaction_id, refunded_at)
    SELECT e.booking_id, t.id, GREATEST(t.updated_at, ph.changed_at)
    FROM provider_earnings e
    JOIN payments p ON p.id = e.payment_id AND p.status = 'refunded'
    JOIN transactions t ON t.payment_id = p.id AND t.kind = 'refund' AND t.status = 'succeeded'
         AND t.currency = p.currency AND t.amount_poisha = p.total_amount_poisha
         AND t.stripe_refund_id IS NOT NULL
    JOIN refund_requests r ON r.id = t.refund_request_id AND r.status = 'succeeded'
    JOIN payment_status_history ph ON ph.payment_id = p.id AND ph.new_status = 'refunded'
         AND ph.source = 'stripe'
    WHERE (target_payment_id IS NULL OR p.id = target_payment_id)
    ON CONFLICT (booking_id) DO NOTHING;
$$;

-- Bookings paid before Feature 4.2 had no provider commission.
SELECT record_provider_earnings(NULL, 0);
SELECT record_provider_earning_refunds(NULL);

COMMIT;
