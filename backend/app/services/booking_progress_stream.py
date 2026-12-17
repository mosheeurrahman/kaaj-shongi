import asyncio
import json
import logging
from uuid import UUID

from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from app.config import settings
from app.core.dependencies import verify_access_session
from app.database import AsyncSessionLocal
from app.schemas.booking_request_schema import BookingAccount, BookingProgressSnapshot
from app.services.booking_request_service import get_booking_progress


logger = logging.getLogger(__name__)
AUTH_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 3
SEND_TIMEOUT_SECONDS = 5
MAX_AUTH_MESSAGE_LENGTH = 4096


async def receive_access_token(websocket: WebSocket) -> str:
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


async def stream_booking_progress(websocket: WebSocket, booking_id: UUID) -> None:
    if websocket.headers.get("origin") not in settings.frontend_urls:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        try:
            token = await receive_access_token(websocket)
        except (TimeoutError, ValueError, RecursionError):
            await websocket.close(code=1008)
            return

        previous = None
        while True:
            async with AsyncSessionLocal() as db:
                user = await verify_access_session(token, db)
            account = BookingAccount(account_type=user["role"], account_id=user["user_id"])
            snapshot = BookingProgressSnapshot.model_validate(await get_booking_progress(booking_id, account))
            payload = snapshot.model_dump(mode="json")
            message = {"type": "heartbeat"} if payload == previous else {"type": "booking_progress", "data": payload}
            await asyncio.wait_for(websocket.send_json(message), timeout=SEND_TIMEOUT_SECONDS)
            previous = payload

            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=POLL_INTERVAL_SECONDS)
            except TimeoutError:
                continue
            if message["type"] != "websocket.disconnect":
                await websocket.close(code=1008)
            return
    except (WebSocketDisconnect, OSError):
        return
    except HTTPException as error:
        await websocket.close(code=1008 if error.status_code in (401, 403, 404) else 1011)
    except Exception as error:
        logger.error("Booking progress stream failed (%s)", type(error).__name__)
        await websocket.close(code=1011)
