BEGIN;

-- These keys let an invoice reference a payment and Checkout attempt for the same booking.
ALTER TABLE payments ADD CONSTRAINT payments_id_booking_id_key UNIQUE (id, booking_id);
ALTER TABLE transactions ADD CONSTRAINT transactions_invoice_reference_key
    UNIQUE (id, payment_id, stripe_payment_intent_id);

CREATE SEQUENCE invoice_number_seq;

CREATE TABLE invoices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID NOT NULL UNIQUE,
    payment_id UUID NOT NULL,
    checkout_transaction_id UUID NOT NULL UNIQUE,
    -- Use a single sequence across years so concurrent transactions get different numbers.
    invoice_number TEXT NOT NULL UNIQUE DEFAULT (
        'KJ-INV-' || to_char(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Dhaka', 'YYYY')
        || '-' || nextval('invoice_number_seq')
    ),

    -- Freeze the invoice details so changes to a profile or catalog cannot change a saved PDF.
    customer_name TEXT NOT NULL CHECK (length(trim(customer_name)) > 0),
    customer_email TEXT NOT NULL CHECK (length(trim(customer_email)) > 0),
    provider_name TEXT NOT NULL CHECK (length(trim(provider_name)) > 0),
    service_items JSONB NOT NULL CHECK (
        jsonb_typeof(service_items) = 'array' AND service_items <> '[]'::jsonb
    ),
    completed_at TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ NOT NULL CHECK (paid_at >= completed_at),
    issued_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    currency TEXT NOT NULL CHECK (currency = 'bdt'),
    service_fee_poisha BIGINT NOT NULL CHECK (service_fee_poisha >= 0),
    platform_fee_poisha BIGINT NOT NULL CHECK (platform_fee_poisha >= 0),
    tax_poisha BIGINT NOT NULL CHECK (tax_poisha >= 0),
    total_paid_poisha BIGINT NOT NULL CHECK (total_paid_poisha > 0),
    stripe_payment_intent_id TEXT NOT NULL UNIQUE CHECK (left(stripe_payment_intent_id, 3) = 'pi_'),

    pdf_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (pdf_status IN ('pending', 'rendering', 'ready', 'failed')),
    pdf_content BYTEA,
    pdf_claim_id UUID,
    pdf_claimed_at TIMESTAMPTZ,
    pdf_next_attempt_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (payment_id, booking_id) REFERENCES payments(id, booking_id),
    FOREIGN KEY (checkout_transaction_id, payment_id, stripe_payment_intent_id)
        REFERENCES transactions(id, payment_id, stripe_payment_intent_id),
    CHECK (total_paid_poisha = service_fee_poisha + platform_fee_poisha + tax_poisha),
    CHECK (
        (pdf_status = 'ready' AND pdf_content IS NOT NULL AND octet_length(pdf_content) > 0)
        OR (pdf_status <> 'ready' AND pdf_content IS NULL)
    ),
    CHECK (
        (pdf_status = 'rendering' AND pdf_claim_id IS NOT NULL AND pdf_claimed_at IS NOT NULL)
        OR (pdf_status <> 'rendering' AND pdf_claim_id IS NULL AND pdf_claimed_at IS NULL)
    )
);

ALTER SEQUENCE invoice_number_seq OWNED BY invoices.invoice_number;

CREATE INDEX idx_invoices_pdf_queue ON invoices (pdf_next_attempt_at, id)
    WHERE pdf_status IN ('pending', 'failed');

CREATE TABLE invoice_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id UUID NOT NULL REFERENCES invoices(id),
    event_type TEXT NOT NULL CHECK (event_type IN ('created', 'pdf_generated', 'pdf_failed')),
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_invoice_events_history ON invoice_events (invoice_id, id);

CREATE TABLE invoice_email_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES invoices(id),
    recipient_email TEXT NOT NULL CHECK (length(trim(recipient_email)) > 0),
    kind TEXT NOT NULL CHECK (kind IN ('automatic', 'resend', 'retry')),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'sending', 'accepted', 'failed', 'uncertain')),
    provider_message_id TEXT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    send_after TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    CHECK (
        (status = 'queued' AND started_at IS NULL AND finished_at IS NULL)
        OR (status = 'sending' AND started_at IS NOT NULL AND finished_at IS NULL)
        OR (status IN ('accepted', 'failed', 'uncertain') AND finished_at IS NOT NULL)
    )
);

CREATE INDEX idx_invoice_email_attempts_history ON invoice_email_attempts (invoice_id, created_at DESC, id);
CREATE INDEX idx_invoice_email_queue ON invoice_email_attempts (send_after, id) WHERE status = 'queued';

CREATE UNIQUE INDEX uq_invoice_automatic_email ON invoice_email_attempts (invoice_id) WHERE kind = 'automatic';
CREATE UNIQUE INDEX uq_invoice_active_email ON invoice_email_attempts (invoice_id)
    WHERE status IN ('queued', 'sending');

COMMIT;
