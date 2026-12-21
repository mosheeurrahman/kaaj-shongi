from app.services import marketplace_service


async def get_categories(db):
    return await marketplace_service.get_categories(db)


async def search_services(db, **filters):
    return await marketplace_service.search(db, providers=False, **filters)


async def filter_providers(request, db, **filters):
    storage = getattr(request.app.state, "supabase", None)
    return await marketplace_service.search(db, providers=True, supabase=storage, **filters)


async def get_provider_profile(request, db, provider_id):
    return await marketplace_service.get_provider_profile(request.app.state.supabase, db, provider_id)
