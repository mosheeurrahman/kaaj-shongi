-- =====================================================
-- KAAJSHONGI
-- MODULE 3: FEATURE 3.2 - SERVICE LIFECYCLE TRACKING
-- =====================================================

BEGIN;

ALTER TABLE bookings
    DROP CONSTRAINT bookings_status_check,
    ADD CONSTRAINT bookings_status_check CHECK (
        status IN (
            'pending', 'accepted', 'on_the_way', 'in_progress',
            'completed', 'declined', 'cancelled'
        )
    );

ALTER TABLE booking_status_history
    DROP CONSTRAINT booking_status_history_status_check,
    ADD CONSTRAINT booking_status_history_status_check CHECK (
        status IN (
            'pending', 'accepted', 'on_the_way', 'in_progress',
            'completed', 'declined', 'cancelled'
        )
    ),
    ADD COLUMN previous_status VARCHAR(20),
    ADD COLUMN actor_id UUID,
    ADD COLUMN transition_order BIGINT GENERATED ALWAYS AS IDENTITY,
    ADD CONSTRAINT booking_status_history_previous_status_check CHECK (
        previous_status IS NULL OR previous_status IN (
            'pending', 'accepted', 'on_the_way', 'in_progress',
            'completed', 'declined', 'cancelled'
        )
    );

-- Each service-progress stage can be recorded only once per booking.
CREATE UNIQUE INDEX uq_booking_status_history_service_progress
    ON booking_status_history (booking_id, status)
    WHERE status IN ('on_the_way', 'in_progress', 'completed');

CREATE TABLE service_execution_records (
    booking_id UUID PRIMARY KEY REFERENCES bookings(booking_id),
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    CONSTRAINT service_execution_records_timestamp_check CHECK (
        isfinite(started_at)
        AND (
            completed_at IS NULL
            OR (isfinite(completed_at) AND completed_at >= started_at)
        )
    )
);

-- Present existing status and schedule records as one activity feed.
CREATE VIEW service_activities AS
SELECT
    h.booking_id,
    'status:' || h.id::text AS activity_id,
    'status_changed'::text AS activity_type,
    h.changed_at AS occurred_at,
    CASE WHEN h.changed_by_customer THEN 'customer' ELSE 'provider' END AS actor_role,
    COALESCE(
        h.actor_id,
        CASE WHEN h.changed_by_customer THEN b.customer_id ELSE b.provider_id END
    ) AS actor_id,
    h.previous_status,
    h.status AS new_status,
    h.reason,
    NULL::jsonb AS schedule_change,
    1 AS activity_group,
    h.transition_order AS activity_order
FROM booking_status_history AS h
JOIN bookings AS b ON b.booking_id = h.booking_id

UNION ALL

SELECT
    b.booking_id,
    'schedule:' || b.booking_id::text || ':' || change.position::text,
    'schedule_changed'::text,
    (change.entry ->> 'changed_at')::timestamptz,
    change.entry ->> 'changed_by',
    CASE change.entry ->> 'changed_by'
        WHEN 'customer' THEN b.customer_id
        WHEN 'provider' THEN b.provider_id
        ELSE NULL
    END,
    NULL::varchar(20),
    NULL::varchar(20),
    NULL::text,
    change.entry,
    0,
    change.position
FROM bookings AS b
CROSS JOIN LATERAL jsonb_array_elements(b.schedule_history)
    WITH ORDINALITY AS change(entry, position);

-- Completed bookings still occupy their originally reserved slots.
DROP INDEX idx_bookings_provider_schedule;

CREATE INDEX idx_bookings_provider_schedule
    ON bookings (provider_id, appointment_date)
    WHERE status IN ('pending', 'accepted', 'on_the_way', 'in_progress', 'completed');

COMMIT;
