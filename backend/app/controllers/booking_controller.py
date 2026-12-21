from app.services import booking_attachment_service, booking_service


async def create_booking_quote(request, db, user):
    return await booking_service.create_booking_quote(request, db, user)


async def estimate_booking(request, db, user):
    return await booking_service.estimate_booking(request, db, user)


async def create_booking(request, idempotency_key, db, user):
    return await booking_service.create_booking(request, idempotency_key, db, user)


async def get_booking_details(booking_id, db, user):
    return await booking_service.get_booking_details(booking_id, db, user)


async def update_booking(booking_id, request, db, user):
    return await booking_service.update_booking(booking_id, request, db, user)


async def get_customer_bookings(db, user):
    return await booking_service.get_customer_bookings(db, user)


async def add_booking_attachments(request, booking_id, service_id, files, db, current_user):
    return await booking_attachment_service.add_booking_attachments(
        request.app.state.supabase, booking_id, service_id, files, db, current_user
    )


async def get_booking_attachments(request, booking_id, db, current_user):
    return await booking_attachment_service.get_booking_attachments(
        request.app.state.supabase, booking_id, db, current_user
    )
