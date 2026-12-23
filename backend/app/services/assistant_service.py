import asyncio
import json
import logging
from datetime import timedelta
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.assistant_schema import AssistantMessage, GeminiAssistantReply, SendAssistantMessage
from app.services import assistant_recommendation_service, assistant_request_service, gemini_service


logger = logging.getLogger(__name__)


async def create_session(db: AsyncSession, customer_id: UUID):
    result = await db.execute(text("""
        INSERT INTO ai_sessions (customer_id)
        VALUES (:customer_id)
        RETURNING id, title, language, created_at, updated_at
    """), {"customer_id": customer_id})
    session = dict(result.mappings().one())
    await db.commit()
    return session


async def list_sessions(db: AsyncSession, customer_id: UUID, limit: int, offset: int):
    # One extra row tells us whether another page exists.
    result = await db.execute(text("""
        SELECT id, title, language, created_at, updated_at
        FROM ai_sessions
        WHERE customer_id = :customer_id
        ORDER BY updated_at DESC, id DESC
        LIMIT :limit OFFSET :offset
    """), {"customer_id": customer_id, "limit": limit + 1, "offset": offset})
    sessions = result.mappings().all()
    return {
        "sessions": sessions[:limit],
        "limit": limit,
        "offset": offset,
        "has_more": len(sessions) > limit,
    }


async def get_session_details(db: AsyncSession, customer_id: UUID, session_id: UUID):
    # A left join keeps empty conversations visible. The shared lock protects the history read.
    result = await db.execute(text("""
        SELECT sessions.id, sessions.title, sessions.language,
               sessions.created_at, sessions.updated_at,
               messages.id AS message_id, messages.role AS message_role,
               messages.content AS message_content, messages.language AS message_language,
               messages.created_at AS message_created_at,
               messages.structured_data -> 'guidance' AS message_guidance
        FROM ai_sessions AS sessions
        LEFT JOIN ai_messages AS messages ON messages.session_id = sessions.id
        WHERE sessions.id = :session_id AND sessions.customer_id = :customer_id
        ORDER BY messages.created_at, messages.id
        FOR SHARE OF sessions
    """), {"customer_id": customer_id, "session_id": session_id})
    rows = result.mappings().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    session_row = rows[0]
    assistant_message_ids = []
    for row in rows:
        if row["message_role"] == "assistant":
            assistant_message_ids.append(row["message_id"])
    recommendations = await assistant_recommendation_service.load_recommendations(
        db, session_id, assistant_message_ids,
    )

    messages = []
    for row in rows:
        if row["message_id"] is not None:
            messages.append({
                "id": row["message_id"],
                "role": row["message_role"],
                "content": row["message_content"],
                "language": row["message_language"],
                "created_at": row["message_created_at"],
                "guidance": row["message_guidance"],
                "recommendations": recommendations.get(row["message_id"], []),
            })
    return {
        "id": session_row["id"],
        "title": session_row["title"],
        "language": session_row["language"],
        "created_at": session_row["created_at"],
        "updated_at": session_row["updated_at"],
        "messages": messages,
    }


async def delete_session(db: AsyncSession, customer_id: UUID, session_id: UUID):
    result = await db.execute(text("""
        DELETE FROM ai_sessions
        WHERE id = :session_id AND customer_id = :customer_id
        RETURNING id
    """), {"customer_id": customer_id, "session_id": session_id})
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    await db.commit()


async def send_message(db: AsyncSession, customer_id: UUID, session_id: UUID, message: SendAssistantMessage):
    async with db.begin():
        session = await load_owned_session(db, customer_id, session_id)
        saved_exchange = await find_saved_exchange(db, session, message)
        if saved_exchange is not None:
            return saved_exchange
        request_id = await assistant_request_service.reserve_model_request(db, customer_id, session_id)
        recent_messages = await load_recent_messages(db, session_id)
        available_categories = await load_active_categories(db)

    try:
        # The reservation is committed, so no database transaction needs to wait for Gemini.
        async with httpx.AsyncClient() as client:
            reply = await gemini_service.generate_assistant_reply(
                client, message.content, recent_messages=recent_messages,
                available_categories=available_categories,
            )

        async with db.begin():
            current_session = await load_owned_session(db, customer_id, session_id)
            released = await assistant_request_service.release_model_request(db, session_id, request_id)
            if not released:
                raise HTTPException(status_code=409, detail="The conversation changed. Reload it and try again.")

            title = current_session["title"]
            if not recent_messages and title == "New conversation":
                title = message.content[:150].strip()
            updated_session = await update_session_for_exchange(db, session_id, title, reply.language)
            return await save_exchange(db, updated_session, message, reply)
    except (Exception, asyncio.CancelledError):
        try:
            async with db.begin():
                await assistant_request_service.release_model_request(db, session_id, request_id)
        except Exception:
            # The reservation expires on its own if the database is unavailable.
            logger.warning("Could not release an assistant reply reservation.")
        raise


async def load_owned_session(db: AsyncSession, customer_id: UUID, session_id: UUID):
    result = await db.execute(text("""
        SELECT id, title, language, created_at, updated_at
        FROM ai_sessions
        WHERE id = :session_id AND customer_id = :customer_id
        FOR UPDATE
    """), {"session_id": session_id, "customer_id": customer_id})
    session = result.mappings().one_or_none()
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return session


async def find_saved_exchange(db: AsyncSession, session, message: SendAssistantMessage):
    result = await db.execute(text("""
        SELECT id, role, content, language, created_at
        FROM ai_messages
        WHERE session_id = :session_id AND id = :message_id
    """), {"session_id": session["id"], "message_id": message.message_id})
    customer_message = result.mappings().one_or_none()
    if customer_message is None:
        return None
    if customer_message["role"] != "customer" or customer_message["content"] != message.content:
        raise HTTPException(status_code=409, detail="This message ID is already in use.")

    result = await db.execute(text("""
        SELECT id, role, content, language, created_at, structured_data -> 'guidance' AS guidance
        FROM ai_messages
        WHERE session_id = :session_id AND role = 'assistant'
          AND structured_data ->> 'in_reply_to' = :message_id
    """), {"session_id": session["id"], "message_id": str(message.message_id)})
    assistant_message = result.mappings().one_or_none()
    if assistant_message is None:
        raise HTTPException(status_code=409, detail="A saved reply for this message is unavailable.")
    assistant_message = dict(assistant_message)
    recommendations = await assistant_recommendation_service.load_recommendations(
        db, session["id"], [assistant_message["id"]],
    )
    assistant_message["recommendations"] = recommendations.get(assistant_message["id"], [])
    return {"session": session, "customer_message": customer_message, "assistant_message": assistant_message}


async def load_recent_messages(db: AsyncSession, session_id: UUID) -> list[AssistantMessage]:
    result = await db.execute(text("""
        SELECT id, role, content, language, created_at
        FROM ai_messages
        WHERE session_id = :session_id
        ORDER BY created_at DESC, id DESC
        LIMIT :limit
    """), {"session_id": session_id, "limit": gemini_service.HISTORY_MESSAGE_LIMIT})
    messages = []
    # Select newest first to limit the query, then send Gemini the original message order.
    for row in reversed(result.mappings().all()):
        messages.append(AssistantMessage.model_validate(row))
    return messages


async def load_active_categories(db: AsyncSession) -> dict[str, str]:
    result = await db.execute(text("""
        SELECT id, name FROM categories WHERE active = TRUE ORDER BY name, id
    """))
    categories = {}
    for row in result.mappings():
        categories[str(row["id"])] = row["name"]
    return categories


async def update_session_for_exchange(db: AsyncSession, session_id: UUID, title: str, language: str):
    # Leave space for both messages to sort after the existing history, even if the clock shifts.
    result = await db.execute(text("""
        UPDATE ai_sessions
        SET title = :title, language = :language,
            updated_at = GREATEST(
                clock_timestamp(),
                updated_at + INTERVAL '2 microseconds',
                (SELECT MAX(created_at) FROM ai_messages WHERE session_id = :session_id)
                    + INTERVAL '2 microseconds'
            )
        WHERE id = :session_id
        RETURNING id, title, language, created_at, updated_at
    """), {"session_id": session_id, "title": title, "language": language})
    return result.mappings().one()


async def save_exchange(db: AsyncSession, session, message: SendAssistantMessage, reply: GeminiAssistantReply):
    customer_result = await db.execute(text("""
        INSERT INTO ai_messages (id, session_id, role, content, language, created_at)
        VALUES (:id, :session_id, 'customer', :content, :language, :created_at)
        ON CONFLICT (id) DO NOTHING
        RETURNING id, role, content, language, created_at
    """), {
        "id": message.message_id,
        "session_id": session["id"],
        "content": message.content,
        "language": reply.language,
        "created_at": session["updated_at"] - timedelta(microseconds=1),
    })
    customer_message = customer_result.mappings().one_or_none()
    if customer_message is None:
        raise HTTPException(status_code=409, detail="This message ID is already in use.")

    structured_data = {
        "in_reply_to": str(message.message_id),
        "guidance": reply.model_dump(exclude={"reply", "language"}),
    }
    assistant_result = await db.execute(text("""
        INSERT INTO ai_messages (session_id, role, content, language, structured_data, created_at)
        VALUES (:session_id, 'assistant', :content, :language, CAST(:structured_data AS jsonb), :created_at)
        RETURNING id, role, content, language, created_at, structured_data -> 'guidance' AS guidance
    """), {
        "session_id": session["id"],
        "content": reply.reply,
        "language": reply.language,
        "structured_data": json.dumps(structured_data, ensure_ascii=False),
        "created_at": session["updated_at"],
    })
    assistant_message = dict(assistant_result.mappings().one())
    assistant_message["recommendations"] = await assistant_recommendation_service.save_recommendations(
        db, session["id"], assistant_message["id"], reply, message.content,
        message.model_dump(include={"latitude", "longitude", "radius_km"}),
    )
    return {"session": session, "customer_message": customer_message, "assistant_message": assistant_message}
