import json
import os
import unittest
from base64 import urlsafe_b64decode
from email import policy
from email.parser import BytesParser
from functools import partial
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

import httpx
from pydantic import SecretStr


REQUIRED_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://test:unused@localhost/unused",
    "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "GEOAPIFY_API_KEY": "unused",
    "JWT_SECRET_KEY": "email-service-in-memory-test-key-only",
}
BREVO_ENV = {
    "BREVO_API_KEY": "mock-api-key",
    "BREVO_SENDER_EMAIL": "sender@example.com",
    "BREVO_SENDER_NAME": "Example Sender",
    "OTP_HASH_SECRET": "mock-otp-secret",
}
MESSAGE = {
    "recipient_email": "recipient@example.com",
    "recipient_name": "Example Recipient",
    "subject": "Test subject",
    "text_content": "Test message",
    "html_content": "<p>Test message</p>",
}


class GmailInvoiceEmailTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, REQUIRED_ENV, clear=True):
            from app.config import Settings
            from app.services import gmail_invoice_email_service

            settings = Settings(
                _env_file=None, gmail_client_id="fixture-client", gmail_client_secret="fixture-secret",
                gmail_refresh_token="fixture-refresh", gmail_sender_email="billing@example.com",
            )
        self.gmail = gmail_invoice_email_service
        self.enterContext(patch.object(self.gmail, "settings", settings))

    async def send_with_responses(self, responses):
        handler = Mock(side_effect=responses)
        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        with patch.object(self.gmail.httpx, "AsyncClient", side_effect=client):
            result = await self.gmail.send_invoice_email("customer@example.com", "KJ-INV-2026-1", b"%PDF-fixture")
        return result, handler

    async def test_gmail_sends_the_original_pdf_as_a_mime_attachment(self):
        result, handler = await self.send_with_responses([
            httpx.Response(200, json={"access_token": "fixture-access"}),
            httpx.Response(200, json={"id": "fixture-message"}),
        ])
        self.assertEqual(("accepted", "fixture-message"), (result.outcome, result.message_id))
        refresh = handler.call_args_list[0].args[0]
        self.assertEqual(parse_qs(refresh.content.decode())["grant_type"], ["refresh_token"])
        send = handler.call_args_list[1].args[0]
        self.assertEqual(send.headers["Authorization"], "Bearer fixture-access")
        message = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(json.loads(send.content)["raw"]))
        self.assertEqual(message["To"], "customer@example.com")
        self.assertIn("Stripe Sandbox test transaction", message.get_body().get_content())
        attachment = next(message.iter_attachments())
        self.assertEqual(attachment.get_filename(), "KJ-INV-2026-1.pdf")
        self.assertEqual(attachment.get_content_type(), "application/pdf")
        self.assertEqual(attachment.get_payload(decode=True), b"%PDF-fixture")

    async def test_refresh_failure_is_definite_but_send_timeout_is_uncertain(self):
        result, handler = await self.send_with_responses([httpx.ConnectError("token service unavailable")])
        self.assertEqual((result.outcome, result.reason), ("failed", "token_service_unavailable"))
        handler.assert_called_once()
        result, handler = await self.send_with_responses([
            httpx.Response(200, json={"access_token": "fixture-access"}),
            httpx.ReadTimeout("send outcome unavailable"),
        ])
        self.assertEqual((result.outcome, result.reason), ("uncertain", "timeout"))
        self.assertEqual(handler.call_count, 2)

    async def test_gmail_rate_limit_keeps_retry_after(self):
        result, _ = await self.send_with_responses([
            httpx.Response(200, json={"access_token": "fixture-access"}),
            httpx.Response(429, headers={"Retry-After": "90"}),
        ])
        self.assertEqual((result.outcome, result.reason, result.retry_after_seconds), ("failed", "rate_limited", 90))


class EmailServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, REQUIRED_ENV | BREVO_ENV, clear=True):
            from app.config import Settings
            from app.services import email_service

            self.settings = Settings(_env_file=None)
        self.service = email_service
        self.enterContext(patch.object(self.service, "settings", self.settings))

    def mock_brevo(self, handler):
        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        return patch.object(self.service.httpx, "AsyncClient", side_effect=client)

    def test_settings_load_optional_values_and_mask_secrets(self):
        from app.config import Settings

        self.assertEqual(self.settings.brevo_api_key.get_secret_value(), BREVO_ENV["BREVO_API_KEY"])
        self.assertEqual(self.settings.brevo_sender_email, BREVO_ENV["BREVO_SENDER_EMAIL"])
        self.assertEqual(self.settings.brevo_sender_name, BREVO_ENV["BREVO_SENDER_NAME"])
        self.assertEqual(self.settings.otp_hash_secret.get_secret_value(), BREVO_ENV["OTP_HASH_SECRET"])
        self.assertNotIn(BREVO_ENV["BREVO_API_KEY"], repr(self.settings))
        self.assertNotIn(BREVO_ENV["OTP_HASH_SECRET"], repr(self.settings))

        with patch.dict(os.environ, REQUIRED_ENV, clear=True):
            settings = Settings(_env_file=None)
        self.assertFalse(settings.brevo_api_key.get_secret_value())
        self.assertFalse(settings.brevo_sender_email)
        self.assertEqual(settings.brevo_sender_name, "KaajShongi")
        self.assertFalse(settings.otp_hash_secret.get_secret_value())

    async def test_acceptance_sends_expected_payload_and_returns_message_id(self):
        handler = Mock(return_value=httpx.Response(201, json={"messageId": "<test@example.com>"}))
        with self.mock_brevo(handler):
            result = await self.service.send_email(**MESSAGE)

        self.assertEqual(result, self.service.EmailDeliveryResult("accepted", "<test@example.com>", http_status=201))
        handler.assert_called_once()
        request = handler.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(request.headers["api-key"], BREVO_ENV["BREVO_API_KEY"])
        self.assertEqual(request.extensions["timeout"]["read"], 10.0)
        self.assertEqual(json.loads(request.content), {
            "sender": {"email": "sender@example.com", "name": "Example Sender"},
            "to": [{"email": "recipient@example.com", "name": "Example Recipient"}],
            "subject": "Test subject",
            "textContent": "Test message",
            "htmlContent": "<p>Test message</p>",
        })

    async def test_acceptance_without_message_id_and_with_one_body_format(self):
        for omitted, included, response_body in (
            ("html_content", "textContent", b"{}"),
            ("text_content", "htmlContent", b"invalid JSON"),
        ):
            with self.subTest(omitted=omitted):
                message = MESSAGE | {omitted: None, "recipient_name": None}
                handler = Mock(return_value=httpx.Response(201, content=response_body))
                with self.mock_brevo(handler):
                    result = await self.service.send_email(**message)

                self.assertEqual(result, self.service.EmailDeliveryResult("accepted", http_status=201))
                payload = json.loads(handler.call_args.args[0].content)
                self.assertIn(included, payload)
                self.assertEqual(len({"textContent", "htmlContent"} & payload.keys()), 1)
                self.assertEqual(payload["to"], [{"email": "recipient@example.com"}])

    async def test_missing_configuration_skips_http(self):
        for field, empty_value in (
            ("brevo_api_key", SecretStr("")),
            ("brevo_sender_email", ""),
            ("brevo_sender_name", ""),
        ):
            with self.subTest(field=field):
                with (
                    patch.object(self.settings, field, empty_value),
                    patch.object(self.service.httpx, "AsyncClient") as client,
                ):
                    result = await self.service.send_email(**MESSAGE)

                self.assertEqual(result, self.service.EmailDeliveryResult("failed", reason="missing_configuration"))
                client.assert_not_called()

    async def test_invalid_message_skips_http(self):
        for overrides in (
            {"recipient_email": "invalid email"},
            {"subject": " "},
            {"text_content": " ", "html_content": None},
        ):
            with self.subTest(overrides=overrides):
                with patch.object(self.service.httpx, "AsyncClient") as client:
                    result = await self.service.send_email(**(MESSAGE | overrides))

                self.assertEqual(result, self.service.EmailDeliveryResult("failed", reason="invalid_message"))
                client.assert_not_called()

    async def test_http_errors_return_sanitized_outcomes_without_retrying(self):
        for status, outcome, reason in (
            (400, "failed", "rejected"),
            (401, "failed", "invalid_credentials"),
            (403, "failed", "invalid_credentials"),
            (408, "uncertain", "timeout"),
            (429, "failed", "rate_limited"),
            (503, "uncertain", "provider_error"),
        ):
            with self.subTest(status=status):
                handler = Mock(return_value=httpx.Response(status, json={"message": "private provider error"}))
                with self.mock_brevo(handler):
                    result = await self.service.send_email(**MESSAGE)

                self.assertEqual(result, self.service.EmailDeliveryResult(outcome, reason=reason, http_status=status))
                handler.assert_called_once()

    async def test_transport_errors_return_uncertain_without_retrying(self):
        for error, reason in (
            (httpx.ReadTimeout("simulated read timeout"), "timeout"),
            (httpx.ReadError("simulated disconnected response"), "network_error"),
        ):
            with self.subTest(reason=reason):
                handler = Mock(side_effect=error)
                with self.mock_brevo(handler):
                    result = await self.service.send_email(**MESSAGE)

                self.assertEqual(result, self.service.EmailDeliveryResult("uncertain", reason=reason))
                handler.assert_called_once()
