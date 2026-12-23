import asyncio
from base64 import b64encode
from dataclasses import dataclass
from typing import Literal

import httpx
from email_validator import EmailNotValidError, validate_email

from app.config import settings


BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"
HTTP_TIMEOUT_SECONDS = 10.0
TOTAL_TIMEOUT_SECONDS = 15.0


def _sender_configuration() -> tuple[str, str, str]:
    return (
        settings.brevo_api_key.get_secret_value().strip(),
        settings.brevo_sender_email.strip(),
        settings.brevo_sender_name.strip(),
    )


def _configuration_error(api_key: str, sender_email: str, sender_name: str) -> str | None:
    if not all((api_key, sender_email, sender_name)):
        return "missing_configuration"
    if not api_key.isascii() or not api_key.isprintable():
        return "invalid_credentials"
    return None


def email_is_configured() -> bool:
    return _configuration_error(*_sender_configuration()) is None


@dataclass(frozen=True)
class EmailDeliveryResult:
    outcome: Literal["accepted", "failed", "uncertain"]
    message_id: str | None = None
    reason: str | None = None
    http_status: int | None = None
    retry_after_seconds: int | None = None


async def send_email(
    *,
    recipient_email: str,
    subject: str,
    recipient_name: str | None = None,
    text_content: str | None = None,
    html_content: str | None = None,
    pdf_attachment: tuple[str, bytes] | None = None,
) -> EmailDeliveryResult:
    """Submit one transactional email and report whether Brevo accepted it."""
    api_key, sender_email, sender_name = _sender_configuration()
    configuration_error = _configuration_error(api_key, sender_email, sender_name)
    if configuration_error:
        return EmailDeliveryResult("failed", reason=configuration_error)

    subject = subject.strip()
    if not subject or not any(body and body.strip() for body in (text_content, html_content)):
        return EmailDeliveryResult("failed", reason="invalid_message")

    try:
        email = validate_email(recipient_email.strip(), check_deliverability=False).normalized
    except EmailNotValidError:
        return EmailDeliveryResult("failed", reason="invalid_message")

    recipient = {"email": email}
    if recipient_name and recipient_name.strip():
        recipient["name"] = recipient_name.strip()

    payload = {
        "sender": {"email": sender_email, "name": sender_name},
        "to": [recipient],
        "subject": subject,
    }
    if text_content and text_content.strip():
        payload["textContent"] = text_content
    if html_content and html_content.strip():
        payload["htmlContent"] = html_content

    if pdf_attachment:
        filename, content = pdf_attachment
        if not filename.endswith(".pdf") or not content.startswith(b"%PDF-"):
            return EmailDeliveryResult("failed", reason="invalid_attachment")
        payload["attachment"] = [{"name": filename, "content": b64encode(content).decode("ascii")}]

    # A transport failure can occur after Brevo receives the request. Send only once.
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT_SECONDS):
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    BREVO_EMAIL_URL,
                    headers={"api-key": api_key, "accept": "application/json"},
                    json=payload,
                )
    except (httpx.TimeoutException, TimeoutError):
        return EmailDeliveryResult("uncertain", reason="timeout")
    except httpx.RequestError:
        return EmailDeliveryResult("uncertain", reason="network_error")

    status = response.status_code
    if status in (401, 403):
        return EmailDeliveryResult("failed", reason="invalid_credentials", http_status=status)
    if status == 429:
        delay = response.headers.get("Retry-After", "")
        return EmailDeliveryResult("failed", reason="rate_limited", http_status=status,
                                   retry_after_seconds=int(delay) if delay.isdecimal() and len(delay) <= 6 else None)
    if status == 408:
        return EmailDeliveryResult("uncertain", reason="timeout", http_status=status)
    if response.is_server_error:
        return EmailDeliveryResult("uncertain", reason="provider_error", http_status=status)
    if not response.is_success:
        return EmailDeliveryResult("failed", reason="rejected", http_status=status)

    try:
        body = response.json()
    except ValueError:
        body = None
    message_id = body.get("messageId") if isinstance(body, dict) else None
    if not isinstance(message_id, str) or not message_id.strip():
        message_id = None
    return EmailDeliveryResult("accepted", message_id=message_id, http_status=status)
