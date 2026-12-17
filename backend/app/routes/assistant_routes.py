from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.assistant_schema import (
    AssistantExchange,
    AssistantSession,
    AssistantSessionDetails,
    AssistantSessionList,
    SendAssistantMessage,
)
from app.services import assistant_service


router = APIRouter(prefix="/api/assistant/sessions", tags=["AI Assistant"])


async def require_customer_id(current_user: dict = Depends(get_current_user)) -> UUID:
    if current_user["role"] != "customer":
        raise HTTPException(status_code=403, detail="Authentication failed.")
    return current_user["user_id"]


@router.post("", response_model=AssistantSession, status_code=status.HTTP_201_CREATED)
async def create_session(
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await assistant_service.create_session(db, customer_id)


@router.get("", response_model=AssistantSessionList)
async def list_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2**63 - 1),
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await assistant_service.list_sessions(db, customer_id, limit, offset)


@router.get("/{session_id}", response_model=AssistantSessionDetails)
async def get_session_details(
    session_id: UUID,
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await assistant_service.get_session_details(db, customer_id, session_id)


@router.post("/{session_id}/messages", response_model=AssistantExchange)
async def send_message(
    session_id: UUID,
    message: SendAssistantMessage,
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
):
    return await assistant_service.send_message(db, customer_id, session_id, message)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: UUID,
    customer_id: UUID = Depends(require_customer_id),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await assistant_service.delete_session(db, customer_id, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
