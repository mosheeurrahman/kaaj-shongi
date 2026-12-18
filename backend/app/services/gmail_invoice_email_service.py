import asyncio
from base64 import urlsafe_b64encode
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP

import httpx
from email_validator import EmailNotValidError, validate_email

from app.config import settings
from app.services.email_service import EmailDeliveryResult


GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def gmail_is_configured() -> bool:
    return all((
        settings.gmail_client_id.strip(), settings.gmail_client_secret.get_secret_value().strip(),
        settings.gmail_refresh_token.get_secret_value().strip(), settings.gmail_sender_email.strip(),
    ))


def build_invoice_message(recipient: str, invoice_number: str, pdf: bytes) -> str:
    sender = validate_email(settings.gmail_sender_email.strip(), check_deliverability=False).normalized
    recipient = validate_email(recipient.strip(), check_deliverability=False).normalized
    email = EmailMessage(policy=SMTP)
    email["From"] = Address("KaajShongi", addr_spec=sender)
    email["To"] = Address(addr_spec=recipient)
    email["Subject"] = f"Your KaajShongi invoice {invoice_number}"
    email.set_content(
        "Your KaajShongi invoice is attached.\n\n"
        "Stripe Sandbox test transaction. No real money transferred.\n"
    )
    email.add_attachment(pdf, maintype="application", subtype="pdf", filename=f"{invoice_number}.pdf")
    return urlsafe_b64encode(email.as_bytes()).decode("ascii")


def read_retry_after(response: httpx.Response) -> int | None:
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdecimal() and len(value) <= 9:
        return int(value)
    return None


def read_response_json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    if isinstance(body, dict):
        return body
    return {}


async def refresh_access_token(client: httpx.AsyncClient) -> str | EmailDeliveryResult:
    try:
        async with asyncio.timeout(15):
            response = await client.post(GOOGLE_TOKEN_URL, data={
                "grant_type": "refresh_token",
                "client_id": settings.gmail_client_id.strip(),
                "client_secret": settings.gmail_client_secret.get_secret_value().strip(),
                "refresh_token": settings.gmail_refresh_token.get_secret_value().strip(),
            })
    except (httpx.RequestError, TimeoutError):
        # A token refresh failure happens before Gmail receives the email.
        return EmailDeliveryResult("failed", reason="token_service_unavailable")
    if response.status_code in (408, 429) or response.is_server_error:
        return EmailDeliveryResult(
            "failed", reason="token_service_unavailable", retry_after_seconds=read_retry_after(response),
        )
    token = read_response_json(response).get("access_token")
    if not response.is_success or not isinstance(token, str) or not token or not token.isascii() or not token.isprintable():
        return EmailDeliveryResult("failed", reason="invalid_credentials")
    return token


def gmail_rate_limited(response: httpx.Response) -> bool:
    if response.status_code == 429:
        return True
    if response.status_code == 403:
        error = read_response_json(response).get("error")
        if isinstance(error, dict) and isinstance(error.get("errors"), list):
            for entry in error["errors"]:
                if isinstance(entry, dict) and entry.get("reason") in ("rateLimitExceeded", "userRateLimitExceeded"):
                    return True
    return False


async def send_invoice_email(recipient: str, invoice_number: str, pdf: bytes) -> EmailDeliveryResult:
    if not gmail_is_configured():
        return EmailDeliveryResult("failed", reason="missing_configuration")
    try:
        raw = build_invoice_message(recipient, invoice_number, pdf)
    except (EmailNotValidError, ValueError):
        return EmailDeliveryResult("failed", reason="invalid_message")

    async with httpx.AsyncClient(timeout=10.0) as client:
        token = await refresh_access_token(client)
        if isinstance(token, EmailDeliveryResult):
            return token
        try:
            async with asyncio.timeout(15):
                response = await client.post(
                    GMAIL_SEND_URL, headers={"Authorization": f"Bearer {token}"}, json={"raw": raw},
                )
        except (httpx.TimeoutException, TimeoutError):
            return EmailDeliveryResult("uncertain", reason="timeout")
        except httpx.RequestError:
            return EmailDeliveryResult("uncertain", reason="network_error")

    if gmail_rate_limited(response):
        return EmailDeliveryResult("failed", reason="rate_limited", retry_after_seconds=read_retry_after(response))
    if response.status_code == 408 or response.is_server_error:
        # Gmail could have accepted the message before a timeout or server error.
        return EmailDeliveryResult("uncertain", reason="provider_error")
    if response.status_code in (401, 403):
        return EmailDeliveryResult("failed", reason="invalid_credentials")
    if not response.is_success:
        return EmailDeliveryResult("failed", reason="rejected")

    message_id = read_response_json(response).get("id")
    if not isinstance(message_id, str) or not message_id:
        message_id = None
    return EmailDeliveryResult("accepted", message_id=message_id)
