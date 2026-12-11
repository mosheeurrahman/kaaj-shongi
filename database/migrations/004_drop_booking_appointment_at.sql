BEGIN;

-- Run after migration 003, with the old backend paused and a rollback snapshot saved.
LOCK TABLE bookings IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
    IF (SELECT count(*) FROM pg_attribute WHERE attrelid = 'bookings'::regclass
        AND attname IN ('appointment_date', 'slot_numbers', 'schedule_history')
        AND attnotnull AND NOT attisdropped) <> 3 THEN
        RAISE EXCEPTION 'Apply the validated schedule migration before dropping appointment_at.';
    END IF;
END $$;

ALTER TABLE bookings DROP COLUMN IF EXISTS appointment_at;

COMMIT;
