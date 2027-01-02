from uuid import UUID
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import chat_service


async def list_conversations(current_user: dict, db: AsyncSession) -> dict:
    return await chat_service.list_user_conversations(current_user, db)


async def ensure_booking_conversation(booking_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    return await chat_service.get_or_create_conversation_for_booking(booking_id, current_user, db)


async def get_messages(
    conversation_id: UUID, current_user: dict, db: AsyncSession, supabase=None
) -> dict:
    return await chat_service.get_conversation_messages(conversation_id, current_user, db, supabase)


# -- chat: Forwards REST text message payload to chat_service
async def post_text_message(
    conversation_id: UUID, current_user: dict, body_text: str, db: AsyncSession
) -> dict:
    return await chat_service.send_text_message(conversation_id, current_user, body_text, db)


async def post_attachment_message(
    conversation_id: UUID,
    current_user: dict,
    body_text: str,
    files: list[UploadFile],
    db: AsyncSession,
    supabase,
) -> dict:
    return await chat_service.send_attachment_message(
        conversation_id, current_user, body_text, files, db, supabase
    )


async def chat_websocket(websocket, conversation_id):
    await chat_service.handle_chat_websocket(websocket, conversation_id)
