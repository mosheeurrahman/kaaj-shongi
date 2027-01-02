from fastapi import HTTPException

from app.core.service_area import in_bangladesh
from app.services import marketplace_service


def validate_origin(filters):
    if not in_bangladesh(filters["latitude"], filters["longitude"]):
        raise HTTPException(422, "Select a location inside Bangladesh.")


async def get_categories(db):
    return await marketplace_service.get_categories(db)


# -- search: Validates search origin and forwards filters to marketplace_service
async def search_services(db, **filters):
    validate_origin(filters)
    return await marketplace_service.search(db, providers=False, **filters)


async def filter_providers(request, db, **filters):
    storage = getattr(request.app.state, "supabase", None)
    validate_origin(filters)
    return await marketplace_service.search(db, providers=True, supabase=storage, **filters)


async def get_provider_profile(request, db, provider_id):
    return await marketplace_service.get_provider_profile(request.app.state.supabase, db, provider_id)
