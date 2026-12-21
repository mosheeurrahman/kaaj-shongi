from app.services import service_catalog


async def create_service(data, current_user, db):
    return await service_catalog.create_service(data, current_user, db)


async def list_services(db):
    return await service_catalog.list_services(db)


async def update_service(service_id, data, current_user, db):
    return await service_catalog.update_service(service_id, data, current_user, db)


async def delete_service(service_id, current_user, db):
    return await service_catalog.delete_service(service_id, current_user, db)


async def get_service_details(db, service_id):
    return await service_catalog.get_service_details(db, service_id)
