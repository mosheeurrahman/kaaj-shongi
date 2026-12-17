# Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)

from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, WebSocket
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import chat_controller as controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.chat_schema import (
    ChatMessageItem,
    ConversationItem,
    ConversationListResponse,
    ConversationMessagesResponse,
    SendMessageRequest,
)
from app.services.chat_service import handle_chat_websocket

router = APIRouter(
    prefix="/api/chat",
    tags=["Customer-Provider Chat"],
)


@router.get("/conversations", response_model=ConversationListResponse)
async def get_conversations(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.list_conversations(current_user, db)


@router.post("/bookings/{booking_id}/conversation", response_model=ConversationItem)
async def open_booking_conversation(
    booking_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.ensure_booking_conversation(booking_id, current_user, db)


@router.get("/conversations/{conversation_id}/messages", response_model=ConversationMessagesResponse)
async def list_conversation_messages(
    request: Request,
    conversation_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    supabase = getattr(request.app.state, "supabase", None)
    return await controller.get_messages(conversation_id, current_user, db, supabase)


@router.post("/conversations/{conversation_id}/messages", response_model=ChatMessageItem, status_code=201)
async def create_text_message(
    conversation_id: UUID,
    data: SendMessageRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.post_text_message(conversation_id, current_user, data.body, db)


@router.post("/conversations/{conversation_id}/attachments", response_model=ChatMessageItem, status_code=201)
async def create_attachment_message(
    request: Request,
    conversation_id: UUID,
    body: str = Form(default=""),
    files: list[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    supabase = request.app.state.supabase
    return await controller.post_attachment_message(
        conversation_id, current_user, body, files, db, supabase
    )


@router.websocket("/ws/{conversation_id}")
async def chat_websocket(websocket: WebSocket, conversation_id: UUID):
    await handle_chat_websocket(websocket, conversation_id)
