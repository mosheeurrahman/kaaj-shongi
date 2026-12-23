from app.services import geocoding_service, location_service


async def get_my_location(db, current_user):
    return await location_service.get_my_location(db, current_user)


async def update_my_location(db, current_user, location_data):
    return await location_service.update_my_location(db, current_user, location_data)


async def search_addresses(data):
    return await geocoding_service.search_addresses(data.query)


async def reverse_address(point):
    return await geocoding_service.reverse_address(point)
