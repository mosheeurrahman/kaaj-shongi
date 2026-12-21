from app.services import provider_profile_service


async def update_provider_profile(db, current_user, data):
    return await provider_profile_service.update_provider_profile(db, current_user, data)


async def upload_provider_profile_picture(request, db, current_user, file):
    return await provider_profile_service.upload_provider_profile_picture(request.app.state.supabase, db, current_user, file)
