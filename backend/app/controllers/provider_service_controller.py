from app.services import provider_listing_service


async def get_provider_service_dashboard(request, current_user, db):
    return await provider_listing_service.get_provider_service_dashboard(request.app.state.supabase, current_user, db)


async def get_provider_service_details(request, service_id, current_user, db):
    return await provider_listing_service.get_provider_service_details(request.app.state.supabase, service_id, current_user, db)


async def reactivate_provider_service(service_id, current_user, db):
    return await provider_listing_service.reactivate_provider_service(service_id, current_user, db)
