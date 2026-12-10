CREATE TABLE booking_idempotency (
    customer_id UUID NOT NULL REFERENCES customers(id),
    idempotency_key VARCHAR NOT NULL,
    request_fingerprint BYTEA NOT NULL,
    booking_id UUID UNIQUE REFERENCES bookings(booking_id),
    response_body JSONB,

    PRIMARY KEY (customer_id, idempotency_key),

    CONSTRAINT booking_idempotency_request_fingerprint_check
        CHECK (octet_length(request_fingerprint) = 32),

    CONSTRAINT booking_idempotency_check
        CHECK ((booking_id IS NULL) = (response_body IS NULL))
);