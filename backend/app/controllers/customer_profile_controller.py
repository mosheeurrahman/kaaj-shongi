from app.services import customer_profile_service


async def my_profile(db, current_user, changes=None):
    return await customer_profile_service.customer_profile(db, current_user, changes)
