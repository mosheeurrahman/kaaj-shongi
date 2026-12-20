BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE payments
    ADD COLUMN commission_bps INTEGER CHECK (commission_bps BETWEEN 0 AND 10000),
    DROP CONSTRAINT payments_status_check,
    ADD CONSTRAINT payments_status_check CHECK (status IN ('unpaid','pending','paid','partially_refunded','refunded'));
ALTER TABLE payment_status_history
    DROP CONSTRAINT payment_status_history_check,
    ADD CONSTRAINT payment_status_history_check CHECK (
        (previous_status = 'unpaid' AND new_status = 'pending')
        OR (previous_status = 'pending' AND new_status IN ('unpaid','paid'))
        OR (previous_status = 'paid' AND new_status IN ('partially_refunded','refunded'))
        OR (previous_status = 'partially_refunded' AND new_status = 'refunded')
    );
ALTER TABLE transactions ADD UNIQUE (id, payment_id);

CREATE TABLE booking_dispute_intents (
    intent_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID NOT NULL,
    customer_id UUID NOT NULL,
    provider_id UUID NOT NULL,
    description TEXT NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 4000),
    attachment_path TEXT,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','checkout_pending','submitted','cancelled','expired','failed','reconciliation_required')),
    payment_id UUID,
    checkout_transaction_id UUID UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp() + INTERVAL '24 hours',
    submitted_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    UNIQUE (intent_id, booking_id, payment_id),
    FOREIGN KEY (booking_id, customer_id, provider_id) REFERENCES bookings(booking_id, customer_id, provider_id),
    FOREIGN KEY (payment_id, booking_id) REFERENCES payments(id, booking_id),
    FOREIGN KEY (checkout_transaction_id, payment_id) REFERENCES transactions(id, payment_id),
    CHECK ((payment_id IS NULL) = (checkout_transaction_id IS NULL)),
    CHECK (status NOT IN ('checkout_pending','submitted','reconciliation_required') OR payment_id IS NOT NULL),
    CHECK ((status = 'submitted') = (submitted_at IS NOT NULL)),
    CHECK ((status IN ('cancelled','expired','failed')) = (closed_at IS NOT NULL)),
    CHECK (expires_at > created_at AND updated_at >= created_at)
);
CREATE UNIQUE INDEX uq_dispute_intents_active_booking ON booking_dispute_intents(booking_id)
    WHERE status IN ('draft','checkout_pending','reconciliation_required');
CREATE INDEX idx_dispute_intents_recovery ON booking_dispute_intents(expires_at)
    WHERE status IN ('draft','checkout_pending','reconciliation_required');
CREATE INDEX idx_dispute_intents_customer ON booking_dispute_intents(customer_id,created_at DESC);

ALTER TABLE booking_disputes
    ADD COLUMN intent_id UUID UNIQUE,
    ADD COLUMN payment_id UUID UNIQUE,
    ADD COLUMN provider_response TEXT,
    ADD COLUMN provider_attachment_path TEXT,
    ADD COLUMN provider_responded_at TIMESTAMPTZ,
    ADD COLUMN decided_by_admin_id UUID REFERENCES admins(id),
    ADD COLUMN decided_at TIMESTAMPTZ,
    ADD UNIQUE (dispute_id, booking_id),
    ADD UNIQUE (dispute_id, payment_id),
    ADD FOREIGN KEY (intent_id, booking_id, payment_id)
        REFERENCES booking_dispute_intents(intent_id, booking_id, payment_id),
    ADD CHECK ((intent_id IS NULL) = (payment_id IS NULL)),
    ADD CHECK (intent_id IS NULL OR cardinality(attachment_paths) <= 1),
    ADD CHECK ((provider_response IS NULL AND provider_attachment_path IS NULL AND provider_responded_at IS NULL)
        OR (provider_response IS NOT NULL AND length(btrim(provider_response)) BETWEEN 1 AND 4000
            AND provider_responded_at IS NOT NULL AND provider_responded_at >= created_at
            AND provider_responded_at < created_at + INTERVAL '48 hours')),
    ADD CHECK (intent_id IS NULL OR review_started_at IS NULL OR
        (provider_responded_at IS NOT NULL AND review_started_at >= provider_responded_at)
        OR review_started_at >= created_at + INTERVAL '48 hours'),
    ADD CHECK ((decided_at IS NULL) = (decided_by_admin_id IS NULL)),
    ADD CHECK (decided_at IS NULL OR (review_started_at IS NOT NULL AND decided_at >= review_started_at
        AND decided_at <= updated_at AND (resolved_at IS NULL OR resolved_at >= decided_at))),
    DROP CONSTRAINT ck_booking_disputes_review,
    ADD CONSTRAINT ck_booking_disputes_review CHECK (
        (intent_id IS NULL AND decided_at IS NULL AND (resolution IS NULL OR resolution IN
            ('resume_completion','rework_required','refund_referral','dismissed')) AND (
            (
            status = 'pending'
            AND reviewed_by_admin_id IS NULL AND review_started_at IS NULL
            AND resolution IS NULL AND resolution_note IS NULL AND resolved_at IS NULL
        ) OR (
            status = 'under_review'
            AND reviewed_by_admin_id IS NOT NULL AND review_started_at IS NOT NULL
            AND resolution IS NULL AND resolved_at IS NULL
        ) OR (
            status IN ('resolved', 'rejected')
            AND reviewed_by_admin_id IS NOT NULL AND review_started_at IS NOT NULL
            AND resolution IS NOT NULL AND resolved_at IS NOT NULL
            AND resolution_note IS NOT NULL AND length(btrim(resolution_note)) > 0
            AND (
                (status = 'rejected' AND resolution = 'dismissed')
                OR (status = 'resolved' AND resolution <> 'dismissed')
            )
        )
        )) OR
        (intent_id IS NOT NULL AND (
            (status IN ('awaiting_provider_response','pending') AND reviewed_by_admin_id IS NULL
                AND review_started_at IS NULL AND resolution IS NULL AND resolution_note IS NULL
                AND resolved_at IS NULL AND decided_at IS NULL
                AND ((status = 'pending') = (provider_responded_at IS NOT NULL)))
            OR (status = 'under_review' AND reviewed_by_admin_id IS NOT NULL AND review_started_at IS NOT NULL
                AND resolution IS NULL AND resolution_note IS NULL AND resolved_at IS NULL AND decided_at IS NULL)
            OR (status IN ('refund_pending','resolved') AND reviewed_by_admin_id IS NOT NULL
                AND decided_at IS NOT NULL AND resolution IS NOT NULL
                AND resolution_note IS NOT NULL AND length(btrim(resolution_note)) > 0
                AND ((status = 'resolved') = (resolved_at IS NOT NULL))
                AND (resolution IN ('partial_refund','full_refund')
                    OR (status = 'resolved' AND resolution = 'no_refund')))
        ))
    );
-- Keep the legacy index as an inference target for old ON CONFLICT statements.
CREATE UNIQUE INDEX uq_disputes_unsettled_booking ON booking_disputes(booking_id)
    WHERE status IN ('awaiting_provider_response','pending','under_review','refund_pending');
CREATE INDEX idx_disputes_settlement_queue ON booking_disputes(status, created_at)
    WHERE status IN ('awaiting_provider_response','refund_pending');

ALTER TABLE booking_status_history
    ALTER COLUMN changed_by_customer DROP NOT NULL,
    ADD COLUMN admin_id UUID REFERENCES admins(id),
    ADD COLUMN settlement_dispute_id UUID UNIQUE,
    ADD FOREIGN KEY (settlement_dispute_id,booking_id) REFERENCES booking_disputes(dispute_id,booking_id),
    ADD CHECK ((admin_id IS NULL AND settlement_dispute_id IS NULL AND changed_by_customer IS NOT NULL)
        OR (admin_id IS NOT NULL AND settlement_dispute_id IS NOT NULL AND changed_by_customer IS NULL
            AND actor_id IS NOT NULL AND actor_id = admin_id AND status = 'completed'
            AND previous_status IS NOT DISTINCT FROM 'awaiting_otp'
            AND reason IS NOT NULL AND length(btrim(reason)) > 0));

ALTER TABLE refund_requests
    ADD COLUMN amount_poisha BIGINT CHECK (amount_poisha > 0),
    ADD COLUMN dispute_id UUID UNIQUE,
    ADD COLUMN reviewed_by_admin_id UUID REFERENCES admins(id),
    ADD FOREIGN KEY (dispute_id,payment_id) REFERENCES booking_disputes(dispute_id,payment_id),
    ADD CHECK (dispute_id IS NULL OR (amount_poisha IS NOT NULL AND reviewed_by_admin_id IS NOT NULL));
-- A NULL amount on a legacy writer still denotes the full amount.
UPDATE refund_requests r SET amount_poisha=p.total_amount_poisha FROM payments p WHERE p.id=r.payment_id;

ALTER TABLE provider_earnings
    ADD COLUMN settlement_dispute_id UUID,
    ADD FOREIGN KEY (settlement_dispute_id,booking_id) REFERENCES booking_disputes(dispute_id,booking_id),
    ADD FOREIGN KEY (settlement_dispute_id,payment_id) REFERENCES booking_disputes(dispute_id,payment_id),
    DROP CONSTRAINT provider_earnings_check,
    ADD CONSTRAINT provider_earnings_check CHECK (CASE WHEN settlement_dispute_id IS NULL
        THEN paid_at >= completed_at ELSE paid_at <= completed_at END);
ALTER TABLE provider_earning_refunds ADD COLUMN deduction_poisha BIGINT CHECK (deduction_poisha >= 0);
UPDATE provider_earning_refunds r SET deduction_poisha=e.gross_poisha-e.commission_poisha
    FROM provider_earnings e WHERE e.booking_id=r.booking_id;
ALTER TABLE provider_earning_refunds ALTER COLUMN deduction_poisha SET NOT NULL;
ALTER TABLE provider_earning_categories ADD COLUMN refund_poisha BIGINT NOT NULL DEFAULT 0
    CHECK (refund_poisha BETWEEN 0 AND gross_poisha-commission_poisha);
UPDATE provider_earning_categories c SET refund_poisha=gross_poisha-commission_poisha
    WHERE EXISTS (SELECT FROM provider_earning_refunds r WHERE r.booking_id=c.booking_id);

ALTER TABLE invoices
    ADD COLUMN settlement_dispute_id UUID,
    ADD FOREIGN KEY (settlement_dispute_id,booking_id) REFERENCES booking_disputes(dispute_id,booking_id),
    ADD COLUMN appointment_date DATE,
    ADD COLUMN slot_numbers SMALLINT[],
    ADD COLUMN refund_amount_poisha BIGINT NOT NULL DEFAULT 0 CONSTRAINT invoices_refund_amount_check CHECK (refund_amount_poisha BETWEEN 0 AND total_paid_poisha),
    ADD COLUMN stripe_refund_id TEXT REFERENCES transactions(stripe_refund_id),
    ADD COLUMN dispute_resolved_at TIMESTAMPTZ,
    ADD COLUMN resolution TEXT,
    ADD COLUMN resolution_note TEXT,
    ADD COLUMN pdf_attempts INTEGER NOT NULL DEFAULT 0,
    ADD CONSTRAINT invoices_settlement_snapshot_check CHECK (settlement_dispute_id IS NULL OR (
        appointment_date IS NOT NULL AND slot_numbers IS NOT NULL AND resolution IS NOT NULL
        AND resolution_note IS NOT NULL AND length(btrim(resolution_note))>0
        AND ((resolution='no_refund' AND refund_amount_poisha=0)
          OR (resolution='partial_refund' AND refund_amount_poisha>0 AND refund_amount_poisha<total_paid_poisha)
          OR (resolution='full_refund' AND refund_amount_poisha=total_paid_poisha)))),
    ADD FOREIGN KEY (settlement_dispute_id,payment_id) REFERENCES booking_disputes(dispute_id,payment_id),
    ADD CONSTRAINT invoices_refund_reference_check CHECK ((refund_amount_poisha = 0) = (stripe_refund_id IS NULL)),
    DROP CONSTRAINT invoices_check,
    ADD CONSTRAINT invoices_check CHECK (CASE WHEN settlement_dispute_id IS NULL
        THEN paid_at >= completed_at ELSE paid_at <= completed_at AND dispute_resolved_at IS NOT NULL END);
UPDATE invoices i SET appointment_date=b.appointment_date,slot_numbers=b.slot_numbers
    FROM bookings b WHERE b.booking_id=i.booking_id;

-- Store only delivery references, never duplicate private statements or evidence.
CREATE TABLE dispute_notifications (
    dispute_id UUID REFERENCES booking_disputes(dispute_id),
    event TEXT CHECK (event IN ('submitted','responded','settled')),
    recipient TEXT CHECK (recipient IN ('customer','provider')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sending','accepted','uncertain','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    due_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(dispute_id,event,recipient)
);
CREATE INDEX idx_dispute_notifications_due ON dispute_notifications(due_at) WHERE status IN ('queued','sending');

CREATE OR REPLACE VIEW service_activities AS
SELECT
    h.booking_id,
    'status:' || h.id::text AS activity_id,
    'status_changed'::text AS activity_type,
    h.changed_at AS occurred_at,
    CASE WHEN h.admin_id IS NOT NULL THEN 'admin' WHEN h.changed_by_customer THEN 'customer' ELSE 'provider' END AS actor_role,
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

-- One proof of completion and original Stripe confirmation for both financial writers.
CREATE VIEW confirmed_booking_finances AS
SELECT b.booking_id, p.id AS payment_id, t.id AS checkout_transaction_id,
       COALESCE(x.completed_at,o.verified_at) AS completed_at,
       GREATEST(t.updated_at,ph.changed_at) AS paid_at, d.dispute_id AS settlement_dispute_id,
       ph.stripe_event_id, d.resolution, d.resolution_note,d.resolved_at,
       r.stripe_refund_id,COALESCE(r.amount_poisha,0) AS refund_poisha
FROM bookings b
JOIN payments p ON p.booking_id=b.booking_id AND p.currency='bdt'
JOIN transactions t ON t.payment_id=p.id AND t.kind='checkout' AND t.status='succeeded'
    AND t.currency=p.currency AND t.amount_poisha=p.total_amount_poisha
    AND left(t.stripe_checkout_session_id,8)='cs_test_' AND t.stripe_payment_intent_id IS NOT NULL
    AND t.last_error_code IS NULL
JOIN LATERAL (
    SELECT stripe_event_id,changed_at FROM payment_status_history
    WHERE payment_id=p.id AND new_status='paid' AND source='stripe' AND stripe_event_id IS NOT NULL
    ORDER BY id LIMIT 1
) ph ON TRUE
LEFT JOIN otps o ON o.booking_id=b.booking_id AND o.type='booking_completion' AND o.status='verified'
LEFT JOIN service_execution_records x ON x.booking_id=b.booking_id
LEFT JOIN booking_disputes d ON d.payment_id=p.id AND d.booking_id=b.booking_id
LEFT JOIN booking_status_history h ON h.settlement_dispute_id=d.dispute_id AND h.admin_id=d.decided_by_admin_id
LEFT JOIN refund_requests rr ON rr.payment_id=p.id AND rr.status='succeeded'
LEFT JOIN transactions r ON r.refund_request_id=rr.id AND r.kind='refund' AND r.status='succeeded'
    AND r.stripe_refund_id IS NOT NULL AND r.currency=p.currency
WHERE b.status='completed' AND NOT EXISTS (
    SELECT FROM booking_disputes active WHERE active.booking_id=b.booking_id AND active.status IN
        ('pending','under_review','awaiting_provider_response','refund_pending')
) AND (
    (d.dispute_id IS NULL AND o.verified_at IS NOT NULL AND p.status IN ('paid','refunded')
        AND NOT EXISTS (SELECT FROM booking_dispute_intents i WHERE i.checkout_transaction_id=t.id))
    OR (d.status='resolved' AND o.otp_id IS NULL AND h.changed_at=x.completed_at AND x.completed_at=d.resolved_at
        AND EXISTS (SELECT FROM booking_dispute_intents i WHERE i.intent_id=d.intent_id
            AND i.checkout_transaction_id=t.id AND i.status='submitted')
        AND ((d.resolution='no_refund' AND p.status='paid' AND rr.id IS NULL)
            OR (rr.dispute_id=d.dispute_id AND r.amount_poisha=rr.amount_poisha
                AND EXISTS (SELECT FROM payment_status_history rh WHERE rh.payment_id=p.id
                    AND rh.source='stripe' AND rh.new_status=p.status) AND
                ((d.resolution='partial_refund' AND p.status='partially_refunded'
                  AND r.amount_poisha <= p.service_subtotal_poisha-round(p.service_subtotal_poisha::numeric*p.commission_bps/10000))
                 OR (d.resolution='full_refund' AND p.status='refunded' AND r.amount_poisha=p.total_amount_poisha)))))
);

CREATE OR REPLACE FUNCTION record_provider_earnings(target_payment_id UUID, rate_bps INTEGER)
RETURNS VOID LANGUAGE SQL AS $$
    WITH new_earnings AS (
        INSERT INTO provider_earnings (
            booking_id, payment_id, checkout_transaction_id, provider_id, currency,
            completed_at, paid_at, gross_poisha, commission_bps, commission_poisha, settlement_dispute_id
        )
        SELECT f.booking_id,p.id,f.checkout_transaction_id,b.provider_id,p.currency,f.completed_at,f.paid_at,
               p.service_subtotal_poisha,COALESCE(p.commission_bps,rate_bps),
               round(p.service_subtotal_poisha::numeric*COALESCE(p.commission_bps,rate_bps)/10000)::bigint,
               f.settlement_dispute_id
        FROM confirmed_booking_finances f JOIN payments p ON p.id=f.payment_id
        JOIN bookings b ON b.booking_id=f.booking_id
        WHERE target_payment_id IS NULL OR p.id=target_payment_id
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

CREATE OR REPLACE FUNCTION record_provider_earning_refunds(target_payment_id UUID)
RETURNS VOID LANGUAGE SQL AS $$
    WITH inserted AS (
        INSERT INTO provider_earning_refunds(booking_id,refund_transaction_id,refunded_at,deduction_poisha)
        SELECT e.booking_id,t.id,t.updated_at,
            CASE WHEN p.status='refunded' THEN e.gross_poisha-e.commission_poisha ELSE t.amount_poisha END
        FROM provider_earnings e
        JOIN payments p ON p.id=e.payment_id
        JOIN transactions t ON t.payment_id=p.id AND t.kind='refund' AND t.status='succeeded'
             AND t.currency=p.currency AND t.stripe_refund_id IS NOT NULL
        JOIN refund_requests r ON r.id=t.refund_request_id AND r.status='succeeded'
        WHERE (target_payment_id IS NULL OR p.id=target_payment_id)
          AND ((p.status='refunded' AND t.amount_poisha=p.total_amount_poisha)
            OR (p.status='partially_refunded' AND t.amount_poisha <= e.gross_poisha-e.commission_poisha
                AND t.amount_poisha=r.amount_poisha AND e.settlement_dispute_id=r.dispute_id))
          AND EXISTS (SELECT FROM payment_status_history ph WHERE ph.payment_id=p.id
                AND ph.new_status=p.status AND ph.source='stripe')
        ON CONFLICT (booking_id) DO NOTHING
        RETURNING booking_id,deduction_poisha
    ), weights AS (
        SELECT c.booking_id,c.category_id,i.deduction_poisha,
            sum(c.gross_poisha-c.commission_poisha) OVER (PARTITION BY c.booking_id ORDER BY category_id) AS running,
            sum(c.gross_poisha-c.commission_poisha) OVER (PARTITION BY c.booking_id) AS total
        FROM provider_earning_categories c JOIN inserted i USING (booking_id)
    ), boundaries AS (
        SELECT *,COALESCE(round(deduction_poisha*running/NULLIF(total,0)),0) AS amount FROM weights
    ), amounts AS (
        SELECT booking_id,category_id,amount-lag(amount,1,0::numeric)
            OVER (PARTITION BY booking_id ORDER BY category_id) AS deduction FROM boundaries
    )
    UPDATE provider_earning_categories c SET refund_poisha=a.deduction::bigint
    FROM amounts a WHERE c.booking_id=a.booking_id AND c.category_id=a.category_id;
$$;
COMMIT;
