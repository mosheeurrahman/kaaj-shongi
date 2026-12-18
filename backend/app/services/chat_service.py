# Feature 3.3: Real-Time Customer-Provider Communication — Member 4 (Fuad)

import asyncio
import json
import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.dependencies import verify_access_session
from app.database import AsyncSessionLocal

logger = logging.getLogger(__name__)

READ_ONLY_STATUSES = ("completed", "cancelled", "declined")
ALLOWED_CHAT_STATUSES = ("accepted", "on_the_way", "in_progress", "awaiting_otp", "completed", "cancelled")
AUTH_TIMEOUT_SECONDS = 5
MAX_AUTH_MESSAGE_LENGTH = 4096
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024


class ChatConnectionManager:
    """In-memory WebSocket room and online-presence manager for booking conversations."""

    def __init__(self) -> None:
        # conversation_id -> set of (websocket, role, user_id)
        self.rooms: dict[str, set[tuple[WebSocket, str, str]]] = {}
        # (role, user_id) -> set of active websockets across chat rooms
        self.online_sockets: dict[tuple[str, str], set[WebSocket]] = {}

    async def connect(self, conversation_id: str, websocket: WebSocket, role: str, user_id: str) -> None:
        self.rooms.setdefault(conversation_id, set()).add((websocket, role, user_id))
        self.online_sockets.setdefault((role, user_id), set()).add(websocket)
        await self.broadcast_presence(conversation_id, role, user_id, online=True)

    async def disconnect(self, conversation_id: str, websocket: WebSocket, role: str, user_id: str) -> None:
        room = self.rooms.get(conversation_id)
        if room:
            room.discard((websocket, role, user_id))
            if not room:
                self.rooms.pop(conversation_id, None)

        user_sockets = self.online_sockets.get((role, user_id))
        still_online = False
        if user_sockets:
            user_sockets.discard(websocket)
            if not user_sockets:
                self.online_sockets.pop((role, user_id), None)
            else:
                still_online = True

        await self.broadcast_presence(conversation_id, role, user_id, online=still_online)

    def is_user_online(self, role: str, user_id: str) -> bool:
        return bool(self.online_sockets.get((role, str(user_id))))

    async def broadcast_to_room(
        self,
        conversation_id: str,
        payload: dict,
        *,
        exclude_websocket: WebSocket | None = None,
    ) -> None:
        room = list(self.rooms.get(conversation_id, ()))
        if not room:
            return
        encoded = jsonable_encoder(payload)
        stale: list[tuple[WebSocket, str, str]] = []
        for ws, role, uid in room:
            if exclude_websocket is not None and ws is exclude_websocket:
                continue
            try:
                await ws.send_json(encoded)
            except Exception:
                stale.append((ws, role, uid))
        for item in stale:
            await self.disconnect(conversation_id, item[0], item[1], item[2])

    async def broadcast_presence(self, conversation_id: str, role: str, user_id: str, *, online: bool) -> None:
        room = list(self.rooms.get(conversation_id, ()))
        for ws, viewer_role, _ in room:
            if viewer_role != role:
                try:
                    await ws.send_json({"type": "presence", "counterparty_online": online})
                except Exception:
                    pass


chat_manager = ChatConnectionManager()


def _is_read_only(booking_status: str) -> bool:
    return booking_status in READ_ONLY_STATUSES


async def ensure_conversation_for_booking(booking_id: UUID) -> None:
    """Automatically create a private conversation when a booking is accepted."""
    try:
        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text("""
                        SELECT booking_id, customer_id, provider_id, status
                        FROM bookings
                        WHERE booking_id = :booking_id
                    """),
                    {"booking_id": str(booking_id)},
                )
            ).mappings().first()
            if row is None or row["status"] not in ALLOWED_CHAT_STATUSES:
                return

            await db.execute(
                text("""
                    INSERT INTO conversations (booking_id, customer_id, provider_id)
                    VALUES (:booking_id, :customer_id, :provider_id)
                    ON CONFLICT (booking_id) DO NOTHING
                """),
                {
                    "booking_id": str(row["booking_id"]),
                    "customer_id": str(row["customer_id"]),
                    "provider_id": str(row["provider_id"]),
                },
            )
            await db.commit()
    except Exception:
        logger.exception("Failed to ensure conversation for booking %s", booking_id)


async def _fetch_conversation_row(
    db: AsyncSession,
    *,
    conversation_id: UUID | None = None,
    booking_id: UUID | None = None,
    viewer_role: str,
    viewer_id: UUID,
) -> dict:
    if viewer_role not in ("customer", "provider"):
        raise HTTPException(status_code=403, detail="Only customers and providers can access chat.")

    if conversation_id is not None:
        where_target = "conv.conversation_id = :target_id"
        target_val = str(conversation_id)
    elif booking_id is not None:
        where_target = "conv.booking_id = :target_id"
        target_val = str(booking_id)
    else:
        raise HTTPException(status_code=400, detail="Conversation or booking identifier required.")

    result = await db.execute(
        text(f"""
            SELECT
                conv.conversation_id,
                conv.booking_id,
                conv.customer_id,
                conv.provider_id,
                conv.created_at,
                conv.last_message_at,
                b.status AS booking_status,
                b.appointment_date,
                b.slot_numbers,
                c.name AS customer_name,
                p.name AS provider_name,
                COALESCE(
                    ARRAY_AGG(s.service_name ORDER BY s.service_name) FILTER (WHERE s.service_name IS NOT NULL),
                    ARRAY[]::VARCHAR[]
                ) AS service_names,
                (
                    SELECT CASE
                        WHEN LENGTH(TRIM(m.body)) > 0 THEN m.body
                        ELSE '[Photo attachment]'
                    END
                    FROM messages m
                    WHERE m.conversation_id = conv.conversation_id
                    ORDER BY m.created_at DESC
                    LIMIT 1
                ) AS last_message_preview
            FROM conversations conv
            JOIN bookings b ON b.booking_id = conv.booking_id
            JOIN customers c ON c.id = conv.customer_id
            JOIN providers p ON p.id = conv.provider_id
            LEFT JOIN booking_items bi ON bi.booking_id = b.booking_id
            LEFT JOIN services s ON s.service_id = bi.service_id
            WHERE {where_target}
            GROUP BY
                conv.conversation_id, conv.booking_id, conv.customer_id, conv.provider_id,
                conv.created_at, conv.last_message_at, b.status, b.appointment_date,
                b.slot_numbers, c.name, p.name
        """),
        {"target_id": target_val},
    )
    row = result.mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    is_customer_owner = viewer_role == "customer" and str(row["customer_id"]) == str(viewer_id)
    is_provider_owner = viewer_role == "provider" and str(row["provider_id"]) == str(viewer_id)
    if not (is_customer_owner or is_provider_owner):
        raise HTTPException(status_code=403, detail="You are not authorized to access this conversation.")

    return dict(row)


def _format_conversation(row: dict, viewer_role: str) -> dict:
    counterparty_role = "provider" if viewer_role == "customer" else "customer"
    counterparty_id = str(row["provider_id"]) if viewer_role == "customer" else str(row["customer_id"])
    counterparty_name = row["provider_name"] if viewer_role == "customer" else row["customer_name"]

    return {
        "conversation_id": row["conversation_id"],
        "booking_id": row["booking_id"],
        "booking_status": row["booking_status"],
        "appointment_date": row["appointment_date"],
        "slot_numbers": list(row["slot_numbers"]),
        "service_names": list(row["service_names"]),
        "counterparty_role": counterparty_role,
        "counterparty_name": counterparty_name,
        "counterparty_online": chat_manager.is_user_online(counterparty_role, counterparty_id),
        "is_read_only": _is_read_only(row["booking_status"]),
        "last_message_preview": row["last_message_preview"],
        "last_message_at": row["last_message_at"],
        "created_at": row["created_at"],
    }


async def get_or_create_conversation_for_booking(
    booking_id: UUID,
    current_user: dict,
    db: AsyncSession,
) -> dict:
    """Return the conversation for an accepted/active/past booking, creating it if missing."""
    viewer_role = current_user["role"]
    viewer_id = current_user["user_id"]

    booking = (
        await db.execute(
            text("SELECT booking_id, customer_id, provider_id, status FROM bookings WHERE booking_id = :id"),
            {"id": str(booking_id)},
        )
    ).mappings().first()
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")

    is_customer = viewer_role == "customer" and str(booking["customer_id"]) == str(viewer_id)
    is_provider = viewer_role == "provider" and str(booking["provider_id"]) == str(viewer_id)
    if not (is_customer or is_provider):
        raise HTTPException(status_code=403, detail="You are not authorized for this booking.")

    if booking["status"] not in ALLOWED_CHAT_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Conversation is only available after the booking has been accepted.",
        )

    await db.execute(
        text("""
            INSERT INTO conversations (booking_id, customer_id, provider_id)
            VALUES (:booking_id, :customer_id, :provider_id)
            ON CONFLICT (booking_id) DO NOTHING
        """),
        {
            "booking_id": str(booking["booking_id"]),
            "customer_id": str(booking["customer_id"]),
            "provider_id": str(booking["provider_id"]),
        },
    )
    await db.commit()

    row = await _fetch_conversation_row(
        db, booking_id=booking_id, viewer_role=viewer_role, viewer_id=viewer_id
    )
    return _format_conversation(row, viewer_role)


async def list_user_conversations(current_user: dict, db: AsyncSession) -> dict:
    """List all active and previous booking conversations for the authenticated user."""
    viewer_role = current_user["role"]
    viewer_id = str(current_user["user_id"])

    if viewer_role not in ("customer", "provider"):
        raise HTTPException(status_code=403, detail="Only customers and providers can access chat.")

    owner_filter = "b.customer_id = :viewer_id" if viewer_role == "customer" else "b.provider_id = :viewer_id"

    # Auto-ensure conversations exist for accepted/active bookings created prior to this feature.
    await db.execute(
        text(f"""
            INSERT INTO conversations (booking_id, customer_id, provider_id)
            SELECT b.booking_id, b.customer_id, b.provider_id
            FROM bookings b
            WHERE {owner_filter}
              AND b.status IN ('accepted', 'on_the_way', 'in_progress', 'awaiting_otp', 'completed')
            ON CONFLICT (booking_id) DO NOTHING
        """),
        {"viewer_id": viewer_id},
    )
    await db.commit()

    conv_owner_filter = (
        "conv.customer_id = :viewer_id" if viewer_role == "customer" else "conv.provider_id = :viewer_id"
    )
    rows = (
        await db.execute(
            text(f"""
                SELECT
                    conv.conversation_id,
                    conv.booking_id,
                    conv.customer_id,
                    conv.provider_id,
                    conv.created_at,
                    conv.last_message_at,
                    b.status AS booking_status,
                    b.appointment_date,
                    b.slot_numbers,
                    c.name AS customer_name,
                    p.name AS provider_name,
                    COALESCE(
                        ARRAY_AGG(s.service_name ORDER BY s.service_name) FILTER (WHERE s.service_name IS NOT NULL),
                        ARRAY[]::VARCHAR[]
                    ) AS service_names,
                    (
                        SELECT CASE
                            WHEN LENGTH(TRIM(m.body)) > 0 THEN m.body
                            ELSE '[Photo attachment]'
                        END
                        FROM messages m
                        WHERE m.conversation_id = conv.conversation_id
                        ORDER BY m.created_at DESC
                        LIMIT 1
                    ) AS last_message_preview
                FROM conversations conv
                JOIN bookings b ON b.booking_id = conv.booking_id
                JOIN customers c ON c.id = conv.customer_id
                JOIN providers p ON p.id = conv.provider_id
                LEFT JOIN booking_items bi ON bi.booking_id = b.booking_id
                LEFT JOIN services s ON s.service_id = bi.service_id
                WHERE {conv_owner_filter}
                GROUP BY
                    conv.conversation_id, conv.booking_id, conv.customer_id, conv.provider_id,
                    conv.created_at, conv.last_message_at, b.status, b.appointment_date,
                    b.slot_numbers, c.name, p.name
                ORDER BY COALESCE(conv.last_message_at, conv.created_at) DESC
            """),
            {"viewer_id": viewer_id},
        )
    ).mappings().all()

    conversations = [_format_conversation(dict(r), viewer_role) for r in rows]
    return {"count": len(conversations), "conversations": conversations}


async def _sign_attachment_url(supabase, file_path: str) -> str | None:
    if supabase is None:
        return None
    try:
        bucket = supabase.storage.from_("problem_image")
        signed = await bucket.create_signed_url(file_path, 3600)
        return signed.get("signedURL") or signed.get("signedUrl")
    except Exception:
        logger.warning("Could not sign chat attachment URL for %s", file_path)
        return None


async def get_conversation_messages(
    conversation_id: UUID,
    current_user: dict,
    db: AsyncSession,
    supabase=None,
) -> dict:
    """Retrieve full conversation metadata and message history."""
    viewer_role = current_user["role"]
    viewer_id = current_user["user_id"]

    conv_row = await _fetch_conversation_row(
        db, conversation_id=conversation_id, viewer_role=viewer_role, viewer_id=viewer_id
    )
    conv_dto = _format_conversation(conv_row, viewer_role)

    msg_rows = (
        await db.execute(
            text("""
                SELECT message_id, conversation_id, sender_role, sender_id, body, created_at
                FROM messages
                WHERE conversation_id = :conversation_id
                ORDER BY created_at ASC
            """),
            {"conversation_id": str(conversation_id)},
        )
    ).mappings().all()

    attachments_by_msg: dict[str, list[dict]] = {}
    if msg_rows:
        att_rows = (
            await db.execute(
                text("""
                    SELECT a.attachment_id, a.message_id, a.file_path, a.content_type
                    FROM message_attachments a
                    JOIN messages m ON m.message_id = a.message_id
                    WHERE m.conversation_id = :conversation_id
                    ORDER BY a.created_at ASC
                """),
                {"conversation_id": str(conversation_id)},
            )
        ).mappings().all()

        for att in att_rows:
            signed_url = await _sign_attachment_url(supabase, att["file_path"])
            attachments_by_msg.setdefault(str(att["message_id"]), []).append(
                {
                    "attachment_id": att["attachment_id"],
                    "file_path": att["file_path"],
                    "url": signed_url,
                    "content_type": att["content_type"],
                }
            )

    messages = [
        {
            "message_id": m["message_id"],
            "conversation_id": m["conversation_id"],
            "sender_role": m["sender_role"],
            "sender_id": m["sender_id"],
            "body": m["body"],
            "attachments": attachments_by_msg.get(str(m["message_id"]), []),
            "created_at": m["created_at"],
        }
        for m in msg_rows
    ]

    return {"conversation": conv_dto, "messages": messages}


async def send_text_message(
    conversation_id: UUID,
    current_user: dict,
    body_text: str,
    db: AsyncSession,
) -> dict:
    """Persist a text message and broadcast it to connected WebSocket participants."""
    cleaned = (body_text or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Message body cannot be empty.")

    viewer_role = current_user["role"]
    viewer_id = current_user["user_id"]

    conv_row = await _fetch_conversation_row(
        db, conversation_id=conversation_id, viewer_role=viewer_role, viewer_id=viewer_id
    )
    if _is_read_only(conv_row["booking_status"]):
        raise HTTPException(
            status_code=409,
            detail="This conversation is read-only because the booking is completed or cancelled.",
        )

    now = datetime.now(timezone.utc)
    inserted = (
        await db.execute(
            text("""
                INSERT INTO messages (conversation_id, sender_role, sender_id, body, created_at)
                VALUES (:conversation_id, :sender_role, :sender_id, :body, :created_at)
                RETURNING message_id, conversation_id, sender_role, sender_id, body, created_at
            """),
            {
                "conversation_id": str(conversation_id),
                "sender_role": viewer_role,
                "sender_id": str(viewer_id),
                "body": cleaned,
                "created_at": now,
            },
        )
    ).mappings().one()

    await db.execute(
        text("UPDATE conversations SET last_message_at = :now WHERE conversation_id = :conversation_id"),
        {"now": now, "conversation_id": str(conversation_id)},
    )
    await db.commit()

    message_dto = {
        "message_id": inserted["message_id"],
        "conversation_id": inserted["conversation_id"],
        "sender_role": inserted["sender_role"],
        "sender_id": inserted["sender_id"],
        "body": inserted["body"],
        "attachments": [],
        "created_at": inserted["created_at"],
    }

    await chat_manager.broadcast_to_room(
        str(conversation_id),
        {"type": "message", "data": message_dto},
    )
    return message_dto


async def send_attachment_message(
    conversation_id: UUID,
    current_user: dict,
    body_text: str,
    files: list[UploadFile],
    db: AsyncSession,
    supabase,
) -> dict:
    """Upload 1-5 problem-related images to Supabase Storage and broadcast the message."""
    if not 1 <= len(files) <= 5:
        raise HTTPException(status_code=400, detail="Upload minimum 1 and maximum 5 images.")

    viewer_role = current_user["role"]
    viewer_id = current_user["user_id"]

    conv_row = await _fetch_conversation_row(
        db, conversation_id=conversation_id, viewer_role=viewer_role, viewer_id=viewer_id
    )
    if _is_read_only(conv_row["booking_status"]):
        raise HTTPException(
            status_code=409,
            detail="This conversation is read-only because the booking is completed or cancelled.",
        )

    validated_files = []
    for file in files:
        content = await file.read(MAX_IMAGE_SIZE_BYTES + 1)
        if not content or len(content) > MAX_IMAGE_SIZE_BYTES:
            raise HTTPException(status_code=400, detail="Each image must be under 5 MB.")

        if content.startswith(b"\xff\xd8\xff"):
            content_type, extension = "image/jpeg", "jpg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            content_type, extension = "image/png", "png"
        elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            content_type, extension = "image/webp", "webp"
        else:
            raise HTTPException(status_code=400, detail="Only valid JPEG, PNG, and WebP images are allowed.")

        if file.content_type and file.content_type != content_type:
            raise HTTPException(status_code=400, detail="Image content does not match its file type.")

        validated_files.append((content, content_type, extension))

    bucket = supabase.storage.from_("problem_image")
    uploaded_paths: list[tuple[str, str]] = []

    try:
        for content, content_type, extension in validated_files:
            path = f"chat/{conversation_id}/{uuid4().hex}.{extension}"
            await bucket.upload(path, content, {"content-type": content_type, "upsert": "false"})
            uploaded_paths.append((path, content_type))

        now = datetime.now(timezone.utc)
        inserted_msg = (
            await db.execute(
                text("""
                    INSERT INTO messages (conversation_id, sender_role, sender_id, body, created_at)
                    VALUES (:conversation_id, :sender_role, :sender_id, :body, :created_at)
                    RETURNING message_id, conversation_id, sender_role, sender_id, body, created_at
                """),
                {
                    "conversation_id": str(conversation_id),
                    "sender_role": viewer_role,
                    "sender_id": str(viewer_id),
                    "body": (body_text or "").strip(),
                    "created_at": now,
                },
            )
        ).mappings().one()

        attachments = []
        for path, content_type in uploaded_paths:
            att_row = (
                await db.execute(
                    text("""
                        INSERT INTO message_attachments (message_id, file_path, content_type, created_at)
                        VALUES (:message_id, :file_path, :content_type, :created_at)
                        RETURNING attachment_id, file_path, content_type
                    """),
                    {
                        "message_id": str(inserted_msg["message_id"]),
                        "file_path": path,
                        "content_type": content_type,
                        "created_at": now,
                    },
                )
            ).mappings().one()
            signed_url = await _sign_attachment_url(supabase, path)
            attachments.append(
                {
                    "attachment_id": att_row["attachment_id"],
                    "file_path": att_row["file_path"],
                    "url": signed_url,
                    "content_type": att_row["content_type"],
                }
            )

        await db.execute(
            text("UPDATE conversations SET last_message_at = :now WHERE conversation_id = :conversation_id"),
            {"now": now, "conversation_id": str(conversation_id)},
        )
        await db.commit()
    except Exception:
        if uploaded_paths:
            try:
                await bucket.remove([p[0] for p in uploaded_paths])
            except Exception:
                logger.exception("Failed to roll back uploaded chat attachments")
        raise

    message_dto = {
        "message_id": inserted_msg["message_id"],
        "conversation_id": inserted_msg["conversation_id"],
        "sender_role": inserted_msg["sender_role"],
        "sender_id": inserted_msg["sender_id"],
        "body": inserted_msg["body"],
        "attachments": attachments,
        "created_at": inserted_msg["created_at"],
    }

    await chat_manager.broadcast_to_room(
        str(conversation_id),
        {"type": "message", "data": message_dto},
    )
    return message_dto


async def _receive_ws_auth_token(websocket: WebSocket) -> str:
    message = await asyncio.wait_for(websocket.receive(), timeout=AUTH_TIMEOUT_SECONDS)
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect()
    raw = message.get("text")
    if raw is None or len(raw) > MAX_AUTH_MESSAGE_LENGTH:
        raise ValueError("Invalid authentication message.")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("type") != "authenticate":
        raise ValueError("Invalid authentication message.")
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise ValueError("Invalid access token.")
    return token


async def handle_chat_websocket(websocket: WebSocket, conversation_id: UUID) -> None:
    """Real-time WebSocket handler for messages, typing indicators, and online presence."""
    origin = websocket.headers.get("origin")
    if origin and origin not in settings.frontend_urls:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    user_role = ""
    user_id_str = ""
    conv_id_str = str(conversation_id)

    try:
        try:
            token = await _receive_ws_auth_token(websocket)
        except (TimeoutError, ValueError, json.JSONDecodeError, RecursionError):
            await websocket.close(code=1008)
            return

        async with AsyncSessionLocal() as db:
            user = await verify_access_session(token, db)
            user_role = user["role"]
            user_id_str = str(user["user_id"])
            conv_row = await _fetch_conversation_row(
                db,
                conversation_id=conversation_id,
                viewer_role=user_role,
                viewer_id=user["user_id"],
            )

        counterparty_role = "provider" if user_role == "customer" else "customer"
        counterparty_id = str(conv_row["provider_id"]) if user_role == "customer" else str(conv_row["customer_id"])

        await chat_manager.connect(conv_id_str, websocket, user_role, user_id_str)
        await websocket.send_json(
            {
                "type": "connected",
                "conversation_id": conv_id_str,
                "counterparty_online": chat_manager.is_user_online(counterparty_role, counterparty_id),
                "is_read_only": _is_read_only(conv_row["booking_status"]),
            }
        )

        while True:
            raw_text = await websocket.receive_text()
            try:
                frame = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON message."})
                continue

            if not isinstance(frame, dict):
                continue

            event_type = frame.get("type")
            if event_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif event_type == "typing":
                await chat_manager.broadcast_to_room(
                    conv_id_str,
                    {
                        "type": "typing",
                        "sender_role": user_role,
                        "is_typing": bool(frame.get("is_typing")),
                    },
                    exclude_websocket=websocket,
                )
            elif event_type == "message":
                body_text = str(frame.get("body") or "")
                try:
                    async with AsyncSessionLocal() as db:
                        await send_text_message(conversation_id, user, body_text, db)
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "detail": exc.detail})

    except (WebSocketDisconnect, OSError):
        pass
    except HTTPException as error:
        await websocket.close(code=1008 if error.status_code in (401, 403, 404) else 1011)
    except Exception as error:
        logger.error("Chat WebSocket error (%s)", type(error).__name__)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        if user_role and user_id_str:
            await chat_manager.disconnect(conv_id_str, websocket, user_role, user_id_str)
