BEGIN;
ALTER TYPE public.booking_dispute_status ADD VALUE 'awaiting_provider_response';
ALTER TYPE public.booking_dispute_status ADD VALUE 'refund_pending';
ALTER TYPE public.booking_dispute_resolution ADD VALUE 'no_refund';
ALTER TYPE public.booking_dispute_resolution ADD VALUE 'partial_refund';
ALTER TYPE public.booking_dispute_resolution ADD VALUE 'full_refund';
COMMIT;
