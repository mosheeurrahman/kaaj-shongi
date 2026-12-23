from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.location_schema import NearbyProvidersRequest


AssistantLanguage = Literal["en", "bn", "mixed"]
AssistantOutcome = Literal["needs_details", "ready_to_match", "off_topic"]
AssistantReplyItem = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\x00]+$")]


class AssistantSession(BaseModel):
    id: UUID
    title: str
    language: AssistantLanguage | None
    created_at: datetime
    updated_at: datetime


class AssistantSessionList(BaseModel):
    sessions: list[AssistantSession]
    limit: int
    offset: int
    has_more: bool


class AssistantGuidance(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: AssistantOutcome
    possible_causes: list[AssistantReplyItem] = Field(max_length=3)
    follow_up_questions: list[AssistantReplyItem] = Field(max_length=2)
    category_id: str | None
    search_terms: list[AssistantReplyItem] = Field(max_length=4)


class GeminiAssistantReply(AssistantGuidance):
    reply: str = Field(min_length=1, max_length=1000, pattern=r"^[^\x00]+$")
    language: AssistantLanguage


class AssistantRecommendation(BaseModel):
    service_id: UUID
    service_name: str
    provider_id: UUID
    provider_name: str
    is_verified: bool
    category_id: UUID
    category_name: str
    price: float
    rank: int
    reason: str
    is_available: bool


class AssistantMessage(BaseModel):
    id: UUID
    role: Literal["customer", "assistant"]
    content: str
    language: AssistantLanguage
    created_at: datetime
    guidance: AssistantGuidance | None = None
    recommendations: list[AssistantRecommendation] = Field(default_factory=list)


class AssistantSessionDetails(AssistantSession):
    messages: list[AssistantMessage]


class SendAssistantMessage(NearbyProvidersRequest):
    message_id: UUID
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]+$")
    ]


class AssistantExchange(BaseModel):
    session: AssistantSession
    customer_message: AssistantMessage
    assistant_message: AssistantMessage
