BEGIN;

ALTER TABLE bookings DROP CONSTRAINT bookings_no_friday_appointment;

CREATE TABLE provider_slot_blocks (
    provider_id UUID NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
    appointment_date DATE NOT NULL CHECK (isfinite(appointment_date)),
    slot_number SMALLINT NOT NULL CHECK (slot_number BETWEEN 1 AND 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (provider_id, appointment_date, slot_number)
);

COMMIT;
