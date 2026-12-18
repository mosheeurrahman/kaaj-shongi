BEGIN;

-- Keep the customer's intent when Stripe's expiration webhook arrives first.
ALTER TABLE transactions ADD COLUMN checkout_cancel_requested_at TIMESTAMPTZ;

-- Keep each signed card decline linked to the Checkout attempt, even after a successful retry.
ALTER TABLE stripe_webhook_events ADD COLUMN checkout_attempt_id UUID REFERENCES transactions(id);
CREATE INDEX idx_stripe_webhook_events_checkout_attempt
    ON stripe_webhook_events (checkout_attempt_id) WHERE checkout_attempt_id IS NOT NULL;

COMMIT;
