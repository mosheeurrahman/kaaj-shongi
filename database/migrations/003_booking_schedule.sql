BEGIN;

-- Pause legacy booking writes for the coordinated cutover before running this file.
ALTER TABLE bookings
    ADD COLUMN IF NOT EXISTS appointment_date DATE,
    ADD COLUMN IF NOT EXISTS slot_numbers SMALLINT[],
    ADD COLUMN IF NOT EXISTS schedule_history JSONB NOT NULL DEFAULT '[]'::jsonb;

DO $$
DECLARE
    missing_count INTEGER;
    invalid_count INTEGER;
    friday_count INTEGER;
    overlap_count INTEGER;
BEGIN
    SELECT count(*) INTO missing_count FROM bookings
    WHERE appointment_date IS NULL OR slot_numbers IS NULL;

    SELECT count(*) INTO invalid_count FROM bookings
    WHERE CASE
        WHEN slot_numbers IS NOT NULL AND array_ndims(slot_numbers) = 1 THEN
            NOT (cardinality(slot_numbers) BETWEEN 1 AND 4 AND array_lower(slot_numbers, 1) = 1
                AND array_position(slot_numbers, NULL::smallint) IS NULL
                AND slot_numbers <@ ARRAY[1, 2, 3, 4]::smallint[]
                AND (SELECT count(DISTINCT slot) FROM unnest(slot_numbers) AS selected(slot))
                    = cardinality(slot_numbers))
        ELSE slot_numbers IS NOT NULL
    END OR (appointment_date IS NOT NULL AND NOT isfinite(appointment_date));

    SELECT count(*) INTO friday_count FROM bookings WHERE extract(isodow FROM appointment_date) = 5;
    SELECT count(*) INTO overlap_count FROM bookings a JOIN bookings b
        ON a.booking_id < b.booking_id AND a.provider_id = b.provider_id
        AND a.appointment_date = b.appointment_date AND a.slot_numbers && b.slot_numbers
    WHERE a.status IN ('pending', 'accepted') AND b.status IN ('pending', 'accepted');

    IF missing_count + invalid_count + friday_count + overlap_count > 0 THEN
        RAISE EXCEPTION 'Schedule preflight failed: missing %, invalid %, Friday %, overlapping pairs %. Correct reviewed records first.',
            missing_count, invalid_count, friday_count, overlap_count;
    END IF;

    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'bookings'::regclass
                   AND conname = 'bookings_valid_slot_numbers') THEN
        ALTER TABLE bookings ADD CONSTRAINT bookings_valid_slot_numbers CHECK (
            CASE WHEN array_ndims(slot_numbers) = 1 THEN
                cardinality(slot_numbers) BETWEEN 1 AND 4 AND array_lower(slot_numbers, 1) = 1
                AND array_position(slot_numbers, NULL::smallint) IS NULL
                AND slot_numbers <@ ARRAY[1, 2, 3, 4]::smallint[]
                AND cardinality(array_positions(slot_numbers, 1::smallint)) <= 1
                AND cardinality(array_positions(slot_numbers, 2::smallint)) <= 1
                AND cardinality(array_positions(slot_numbers, 3::smallint)) <= 1
                AND cardinality(array_positions(slot_numbers, 4::smallint)) <= 1
            ELSE false END
        );
    END IF;

    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'bookings'::regclass
                   AND conname = 'bookings_no_friday_appointment') THEN
        ALTER TABLE bookings ADD CONSTRAINT bookings_no_friday_appointment
            CHECK (extract(isodow FROM appointment_date) <> 5);
    END IF;

    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'bookings'::regclass
                   AND conname = 'bookings_schedule_history_array') THEN
        ALTER TABLE bookings ADD CONSTRAINT bookings_schedule_history_array
            CHECK (jsonb_typeof(schedule_history) = 'array');
    END IF;

    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid = 'bookings'::regclass
                   AND conname = 'bookings_appointment_date_finite') THEN
        ALTER TABLE bookings ADD CONSTRAINT bookings_appointment_date_finite CHECK (isfinite(appointment_date));
    END IF;
END $$;

UPDATE bookings AS b
SET slot_numbers = ARRAY(SELECT slot FROM unnest(b.slot_numbers) AS selected(slot) ORDER BY slot)
WHERE b.slot_numbers <> ARRAY(SELECT slot FROM unnest(b.slot_numbers) AS selected(slot) ORDER BY slot);

ALTER TABLE bookings
    ALTER COLUMN appointment_date SET NOT NULL,
    ALTER COLUMN slot_numbers SET NOT NULL,
    ALTER COLUMN schedule_history SET DEFAULT '[]'::jsonb,
    ALTER COLUMN schedule_history SET NOT NULL,
    VALIDATE CONSTRAINT bookings_valid_slot_numbers,
    VALIDATE CONSTRAINT bookings_no_friday_appointment,
    VALIDATE CONSTRAINT bookings_schedule_history_array,
    VALIDATE CONSTRAINT bookings_appointment_date_finite;

CREATE INDEX IF NOT EXISTS idx_bookings_provider_schedule
    ON bookings (provider_id, appointment_date) WHERE status IN ('pending', 'accepted');

COMMIT;
