from app.services import location_service


async def get_customer_location(db, current_user):
    return await location_service.get_customer_location(db, current_user)


async def update_my_location(db, current_user, location_data):
    return await location_service.update_my_location(db, current_user, location_data)
