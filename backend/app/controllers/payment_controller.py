from app.services import checkout_service, payment_service, refund_service, stripe_webhook_service


async def get_checkout_summary(booking_id, customer_id, db):
    return await payment_service.get_checkout_summary(db, booking_id, customer_id)


async def start_checkout(booking_id, customer_id, db):
    return await checkout_service.start_checkout(db, booking_id, customer_id)


async def cancel_checkout(booking_id, body, customer_id, db):
    return await checkout_service.cancel_checkout(db, booking_id, customer_id, body.checkout_session_id)


async def check_checkout_status(booking_id, customer_id, db):
    return await stripe_webhook_service.check_checkout_status(db, booking_id, customer_id)


async def stripe_webhook(payload, signature, db):
    event = stripe_webhook_service.verify_event(payload, signature)
    return await stripe_webhook_service.process_webhook(db, event)


async def create_refund_request(booking_id, body, customer_id, db):
    return await refund_service.create_customer_request(db, booking_id, customer_id, body.reason)


async def list_customer_refund_requests(booking_id, customer_id, db, page, limit):
    return await refund_service.list_customer_requests(db, booking_id, customer_id, page, limit)


async def list_transactions(account, db, page, limit):
    return await payment_service.list_transactions(db, account, page, limit)
