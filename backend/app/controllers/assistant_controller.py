from fastapi import Response, status

from app.services import assistant_service


async def create_session(customer_id, db):
    return await assistant_service.create_session(db, customer_id)


async def list_sessions(limit, offset, customer_id, db):
    return await assistant_service.list_sessions(db, customer_id, limit, offset)


async def get_session_details(session_id, customer_id, db):
    return await assistant_service.get_session_details(db, customer_id, session_id)


async def send_message(session_id, message, customer_id, db):
    return await assistant_service.send_message(db, customer_id, session_id, message)


async def delete_session(session_id, customer_id, db):
    await assistant_service.delete_session(db, customer_id, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
