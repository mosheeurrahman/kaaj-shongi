from fastapi.responses import StreamingResponse

from app.services import provider_earnings_service as earnings


async def get_summary(provider_id, db, filters):
    return await earnings.get_summary(db, provider_id, filters)


async def get_series(provider_id, db, query):
    return await earnings.get_series(db, provider_id, query, query.period)


async def get_categories(provider_id, db, query):
    return await earnings.get_categories(db, provider_id, query, query.limit)


async def list_history(provider_id, db, query):
    return await earnings.list_history(db, provider_id, query, query.page, query.limit)


async def get_job(booking_id, provider_id, db):
    return await earnings.get_job(db, provider_id, booking_id)


async def export_csv(provider_id, db, filters):
    return StreamingResponse(
        earnings.stream_csv(db, provider_id, filters),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="provider-earnings.csv"'},
    )
