"""Exercise the real subscription ledger on disposable PostgreSQL with mocked Stripe and Brevo."""
import asyncio
import os
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql+asyncpg:///unused", "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused", "GEOAPIFY_API_KEY": "unused", "JWT_SECRET_KEY": "unused",
}):
    from app.config import settings
    from app.services import subscription_service as subscriptions, stripe_checkout_service as stripe
    from app.services.stripe_webhook_service import process_webhook


URL = os.getenv("SETTLEMENT_TEST_DATABASE_URL")


@unittest.skipUnless(URL, "requires disposable PostgreSQL")
class SubscriptionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(URL)
        self.assertEqual(url.database, "kaaj_test")
        self.assertFalse(url.host)
        self.assertTrue(url.query["host"].startswith("/tmp/"))
        engine = create_async_engine(url, hide_parameters=True)
        self.addAsyncCleanup(engine.dispose)
        self.session = async_sessionmaker(engine, expire_on_commit=False)
        self.enterContext(patch.object(settings, "stripe_secret_key", SecretStr("sk_test_fixture")))
        self.send = self.enterContext(patch.object(subscriptions.email_service, "send_email", new_callable=AsyncMock))
        client = self.enterContext(patch.object(stripe.httpx, "AsyncClient")).return_value.__aenter__.return_value
        self.post = client.post = AsyncMock()
        self.post.side_effect = self.create
        self.get = client.get = AsyncMock()
        self.get.side_effect = lambda *a, **kw: httpx.Response(200, json=self.checkout)
        async with self.session.begin() as db:
            for table in ("providers", "admins"):
                account_id = await db.scalar(text(f"""INSERT INTO {table}(name,email,password_hash)
                    VALUES ('Fixture',:email,'unused') RETURNING id"""), {"email": uuid4().hex + "@example.org"})
                setattr(self, table[:-1], account_id)
            self.verification = await db.scalar(text("""
                INSERT INTO provider_verifications(provider_id,status,identity_path,certificate_path,eligibility,
                    submitted_at,reviewed_at,reviewed_by)
                VALUES (:provider,'approved','id','cert','{}',now(),clock_timestamp(),:admin) RETURNING id
            """), {"provider": self.provider, "admin": self.admin})

    def create(self, url, headers, data):
        self.assertEqual(headers["Idempotency-Key"], data["client_reference_id"])
        self.assertEqual(data["mode"], "payment")
        self.assertEqual(data["line_items[0][price_data][unit_amount]"], 20000)
        self.assertTrue(data["success_url"].endswith("/provider/verification?checkout=returned"))
        self.checkout = {
            "id": "cs_test_" + headers["Idempotency-Key"], "status": "open", "payment_status": "unpaid",
            "client_reference_id": data["client_reference_id"], "mode": "payment", "currency": "bdt",
            "url": "https://checkout.stripe.com/test", "amount_total": 20000, "livemode": False,
            "metadata": {k[9:-1]: v for k, v in data.items() if k.startswith("metadata[")},
        }
        return httpx.Response(200, json=self.checkout)

    async def start(self):
        async with self.session() as db:
            return (await subscriptions.start_checkout(db, self.provider))["id"]

    async def row(self, attempt):
        async with self.session() as db:
            return (await db.execute(text("""
                SELECT s.*,m.is_verified FROM provider_subscriptions s
                JOIN provider_verification_metrics m USING(provider_id) WHERE s.id=:id
            """), {"id": attempt})).mappings().one()

    def event(self):
        return {"type": "checkout.session.completed", "id": "evt_"+uuid4().hex, "livemode": False,
                "data": {"object": {**self.checkout, "status": "complete", "payment_status": "paid",
                                    "payment_intent": "pi_"+uuid4().hex}}}

    async def deliver(self, event):
        async with self.session() as db:
            return (await process_webhook(db, event))["status"]

    async def test_manual_renewal_and_duplicate_events(self):
        first, duplicate = await asyncio.gather(self.start(), self.start())
        self.assertEqual(first, duplicate)
        self.assertFalse((await self.row(first))["is_verified"])
        event = self.event()
        self.send.side_effect = RuntimeError("Simulated email failure")
        self.assertEqual(await self.deliver(event), "processed")
        self.assertEqual(await self.deliver(event), "duplicate")
        await self.deliver({**event, "id":"evt_"+uuid4().hex})
        self.send.assert_awaited_once()
        term = await self.row(first)
        self.assertTrue(term["is_verified"])
        self.assertEqual(term["valid_from"], term["paid_at"])
        self.assertEqual(term["valid_until"]-term["valid_from"], timedelta(days=30))
        self.send.side_effect = None
        renewal = await self.start()
        await self.deliver(self.event())
        self.assertEqual((await self.row(renewal))["valid_from"], term["valid_until"])
        async with self.session.begin() as db:
            await db.execute(text("""
                UPDATE provider_subscriptions SET paid_at=now()-interval '720 hours',
                    valid_from=now()-interval '720 hours',valid_until=now() WHERE provider_id=:provider
            """), {"provider": self.provider})
        self.assertFalse((await self.row(first))["is_verified"])
        after = await self.start()
        await self.deliver(self.event())
        term = await self.row(after)
        self.assertEqual(term["valid_from"], term["paid_at"])

    async def test_invalid_payment_and_revocation(self):
        attempt = await self.start()
        event = self.event()
        for field, value in (("amount_total", 200), ("currency", "usd"), ("id","cs_test_other"), ("payment_intent", None)):
            with self.assertRaises(HTTPException):
                await self.deliver({**event, "data":{"object":{**event["data"]["object"], field:value}}})
        async with self.session.begin() as db:
            await db.execute(text("""
                UPDATE provider_verifications SET status='revoked',reason='Review',revoked_at=clock_timestamp(),
                    revoked_by=:admin WHERE id=:id
            """), {"admin": self.admin, "id": self.verification})
        await self.deliver(event)
        term = await self.row(attempt)
        self.assertEqual(term["status"], "review")
        self.assertIsNotNone(term["paid_at"])
        self.assertFalse(term["is_verified"])
        self.send.assert_not_awaited()
        with self.assertRaises(HTTPException):
            await self.start()

    async def test_decline_and_return_only_settle_from_authoritative_event(self):
        attempt = await self.start()
        event = self.event()
        obj = event["data"]["object"]
        await self.deliver({
            "id": "evt_"+uuid4().hex, "type": "payment_intent.payment_failed", "livemode": False,
            "data": {"object": {"id": obj["payment_intent"], "amount": 20000, "currency": "bdt",
                                "metadata": obj["metadata"]}},
        })
        row = await self.row(attempt)
        self.assertIn("declined", row["last_error"])
        self.assertFalse(row["is_verified"])
        self.checkout = obj
        async with self.session() as db:
            with patch.object(stripe, "find_checkout_completion_event", side_effect=[None, event]):
                self.assertEqual(await subscriptions.check_checkout(db, self.provider, attempt), {"status": "pending"})
                self.assertEqual(await subscriptions.check_checkout(db, self.provider, attempt), {"status": "paid"})
        self.assertTrue((await self.row(attempt))["is_verified"])
        self.send.assert_awaited_once()

    async def test_unknown_checkout_stops_before_idempotency_expires(self):
        self.post.side_effect = httpx.ReadTimeout("Unknown result")
        with self.assertRaises(HTTPException):
            await self.start()
        async with self.session.begin() as db:
            attempt = await db.scalar(text("""
                UPDATE provider_subscriptions SET created_at=now()-interval '25 hours'
                WHERE provider_id=:provider RETURNING id
            """), {"provider": self.provider})
        for _ in range(2):
            with self.assertRaises(HTTPException) as error:
                await self.start()
            self.assertEqual(error.exception.status_code, 409)
        self.post.assert_awaited_once()
        self.assertEqual((await self.row(attempt))["status"], "review")

    async def test_recovered_subscription_binds_the_confirmed_intent(self):
        attempt = await self.start()
        event = self.event()
        self.checkout = event["data"]["object"]
        async with self.session() as db:
            with patch.object(stripe, "find_checkout_completion_event", return_value=None):
                await subscriptions.check_checkout(db, self.provider, attempt)
        row = await self.row(attempt)
        self.assertEqual(row["stripe_payment_intent_id"], self.checkout["payment_intent"])
        with self.assertRaises(HTTPException) as conflict:
            await self.deliver(self.event())
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertFalse((await self.row(attempt))["is_verified"])
        await self.deliver(event)
        self.assertTrue((await self.row(attempt))["is_verified"])

    async def test_failure_timeout_cancel_and_expiry(self):
        self.post.side_effect = None
        self.post.return_value = httpx.Response(400, json={"error":{"type":"invalid_request_error"}})
        with self.assertRaises(HTTPException):
            await self.start()
        self.post.side_effect = httpx.ReadTimeout("Simulated timeout")
        with self.assertRaises(HTTPException):
            await self.start()
        key = self.post.await_args.kwargs["headers"]["Idempotency-Key"]
        self.post.side_effect = self.create
        attempt = await self.start()
        self.assertEqual(str(attempt), key)
        async with self.session() as db:
            with self.assertRaises(HTTPException):
                await subscriptions.cancel_checkout(db, uuid4(), attempt)
            self.post.side_effect = None
            self.post.return_value = httpx.Response(200, json={**self.checkout, "status":"expired"})
            self.assertEqual(await subscriptions.cancel_checkout(db, self.provider, attempt), {"status":"cancelled"})
        self.post.side_effect = self.create
        next_attempt = await self.start()
        await self.deliver({"id":"evt_"+uuid4().hex,"type":"checkout.session.expired","livemode":False,
                            "data":{"object":{**self.checkout,"status":"expired"}}})
        self.assertEqual((await self.row(next_attempt))["status"], "expired")
