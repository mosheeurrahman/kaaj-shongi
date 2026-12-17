# Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)

from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field


class MessageAttachmentItem(BaseModel):
    attachment_id: UUID
    file_path: str
    url: str | None = None
    content_type: str


class ChatMessageItem(BaseModel):
    message_id: UUID
    conversation_id: UUID
    sender_role: Literal["customer", "provider"]
    sender_id: UUID
    body: str
    attachments: list[MessageAttachmentItem] = []
    created_at: datetime


class ConversationItem(BaseModel):
    conversation_id: UUID
    booking_id: UUID
    booking_status: str
    appointment_date: date
    slot_numbers: list[int]
    service_names: list[str]
    counterparty_role: Literal["customer", "provider"]
    counterparty_name: str
    counterparty_online: bool = False
    is_read_only: bool = False
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    created_at: datetime


class ConversationListResponse(BaseModel):
    count: int
    conversations: list[ConversationItem]


class ConversationMessagesResponse(BaseModel):
    conversation: ConversationItem
    messages: list[ChatMessageItem]


class SendMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
