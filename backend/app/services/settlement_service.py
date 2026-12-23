from fastapi import HTTPException
from sqlalchemy import text

from app.services.booking_request_service import complete_service_execution
from app.services.invoice_service import create_paid_booking_invoice
from app.services.provider_earnings_service import record_earning, record_refund


async def finalize_settlement(db, dispute_id):
    """Caller holds the booking lock. Roll back completion unless all financial proof agrees."""
    params = {"id": dispute_id}
    await db.execute(text("""
        UPDATE booking_disputes d SET status='resolved', resolved_at=clock_timestamp()
        WHERE dispute_id=:id AND status='refund_pending' AND EXISTS (
            SELECT FROM refund_requests r JOIN transactions t ON t.refund_request_id=r.id
            WHERE r.dispute_id=d.dispute_id AND r.status='succeeded' AND t.status='succeeded'
              AND r.amount_poisha=t.amount_poisha AND t.stripe_refund_id IS NOT NULL)
    """), params)
    row = (await db.execute(text("""
        UPDATE bookings b SET status='completed' FROM booking_disputes d
        WHERE d.dispute_id=:id AND d.status='resolved' AND d.booking_id=b.booking_id AND b.status='awaiting_otp'
        RETURNING b.booking_id,d.payment_id,d.resolved_at
    """), params)).mappings().first()
    if not row:
        raise HTTPException(409, "This dispute cannot be completed.")
    await complete_service_execution(db, row["booking_id"], row["resolved_at"])
    await db.execute(text("""
        INSERT INTO booking_status_history(booking_id,status,previous_status,changed_by_customer,actor_id,
            admin_id,settlement_dispute_id,changed_at,reason)
        SELECT booking_id,'completed','awaiting_otp',NULL,decided_by_admin_id,decided_by_admin_id,
            dispute_id,resolved_at,resolution_note FROM booking_disputes WHERE dispute_id=:id
    """), params)
    proof = (await db.execute(text("""
        SELECT * FROM confirmed_booking_finances WHERE settlement_dispute_id=:id
    """), params)).mappings().first()
    if not proof:
        raise HTTPException(409, "Settlement payment or refund needs reconciliation.")
    await record_earning(db, row["payment_id"])
    if proof["refund_poisha"]:
        await record_refund(db, row["payment_id"])
    invoice = await create_paid_booking_invoice(
        db, row["payment_id"], proof["checkout_transaction_id"], proof["stripe_event_id"],
    )
    if not invoice:
        raise HTTPException(409, "An invoice already exists for this settlement.")
    await db.execute(text("""
        INSERT INTO dispute_notifications(dispute_id,event,recipient)
        VALUES (:id,'settled','customer'),(:id,'settled','provider')
    """), params)
