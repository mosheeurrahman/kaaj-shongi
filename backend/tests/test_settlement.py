"""Opt in with SETTLEMENT_TEST_DATABASE_URL pointing at an isolated, migrated Unix-socket kaaj_test DB."""
import asyncio
import hmac
import json
import os
import time
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, UploadFile
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.datastructures import Headers

from test_feature_32 import BookingAccount
from app.schemas.booking_dispute_schema import ResolveBookingDispute, SubmitBookingDispute
from app import invoice_pdf_worker as worker
from app.config import settings
from app.database import get_db
from app.core.dependencies import get_current_user
from app.routes import booking_request_routes, invoice_routes, payment_routes
from app.schemas.booking_dispute_schema import BookingDisputes, AdminBookingDispute, AdminDisputePage
from app.schemas.invoice_schema import InvoiceDetails
from app.schemas.provider_earnings_schema import EarningsJobDetail
from app.storage import sign_problem_image
from app.schemas.provider_earnings_schema import EarningsFilters
from app.services import (
    booking_completion_service as completion, booking_request_service as bookings,
    booking_dispute_service as disputes, checkout_service, email_service, invoice_service,
    invoice_pdf_service, otp_service, provider_earnings_service as earnings,
    refund_processing_service as refunds, stripe_checkout_service as stripe,
    review_service, service_payment_verification, stripe_refund_service, stripe_webhook_service as webhooks,
)

URL = os.getenv("SETTLEMENT_TEST_DATABASE_URL")


def image_bytes():
    data = BytesIO()
    Image.new("RGB", (3, 3)).save(data, format="PNG")
    return data.getvalue()


def image():
    return UploadFile(BytesIO(image_bytes()), headers=Headers({"content-type": "image/png"}))


@unittest.skipUnless(URL, "requires disposable PostgreSQL")
class PaidBookingFixture(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(URL)
        self.assertEqual(url.database, "kaaj_test")
        self.assertFalse(url.host)
        self.assertTrue(url.query["host"].startswith("/tmp/"))
        engine = create_async_engine(url, hide_parameters=True)
        self.addAsyncCleanup(engine.dispose)
        self.session = async_sessionmaker(engine, expire_on_commit=False)
        self.enterContext(patch.object(bookings, "engine", engine))
        for module in (worker, disputes):
            self.enterContext(patch.object(module, "AsyncSessionLocal", self.session))
        self.enterContext(patch.object(worker, "engine", engine))
        self.enterContext(patch.object(settings, "provider_commission_bps", 1000))
        self.enterContext(patch.object(settings, "otp_hash_secret", SecretStr(uuid4().hex)))
        self.enterContext(patch.object(settings, "stripe_secret_key", SecretStr("sk_test_fixture")))
        self.enterContext(patch.object(otp_service, "generate_otp", return_value="123456"))
        self.send = AsyncMock(return_value=email_service.EmailDeliveryResult("accepted", "fixture"))
        for module in (email_service, otp_service, completion):
            self.enterContext(patch.object(module, "email_is_configured", return_value=True))
        for module in (email_service, otp_service):
            self.enterContext(patch.object(module, "send_email", self.send))
        self.open = self.enterContext(patch.object(stripe, "open_checkout", side_effect=self.open_session))
        self.refund = self.enterContext(patch.object(stripe_refund_service, "send_refund", side_effect=self.refund_result))
        self.bucket = SimpleNamespace(upload=AsyncMock(), remove=AsyncMock(), download=AsyncMock(return_value=b"private"),
                                      create_signed_url=AsyncMock(return_value={"signedURL": "customer-image"}))
        self.storage = SimpleNamespace(storage=SimpleNamespace(
            get_bucket=AsyncMock(return_value=SimpleNamespace(public=False)), from_=lambda _: self.bucket))
        async with engine.begin() as db:
            for table in ("customers", "providers", "admins"):
                uid = await db.scalar(text(f"""INSERT INTO {table}(name,email,password_hash)
                    VALUES ('Fixture',:email,'unused') RETURNING id"""), {"email": uuid4().hex+"@example.org"})
                setattr(self, table[:-1], BookingAccount(account_id=uid, account_type=table[:-1]))
            category = await db.scalar(text("INSERT INTO categories(name) VALUES (:name) RETURNING id"), {"name": uuid4().hex})
            service = await db.scalar(text("""INSERT INTO services(service_name,category_id,provider_id,price)
                VALUES ('Repair',:category,:provider,100) RETURNING service_id"""),
                {"provider": self.provider.account_id, "category": category})
        self.service_id = service
        await self.new_booking("2026-01-04")
        self.body = SubmitBookingDispute(description="Not finished")

    async def new_booking(self, day):
        async with self.session.begin() as db:
            self.bid = await db.scalar(text("""INSERT INTO bookings(customer_id,provider_id,status,appointment_date,
                slot_numbers,service_address,platform_fee,tax_amount)
                VALUES (:customer,:provider,'in_progress',CAST(:day AS text)::date,'{1}','Test',10,5) RETURNING booking_id"""),
                {"provider": self.provider.account_id, "customer": self.customer.account_id, "day":day})
            await db.execute(text("""INSERT INTO booking_items(booking_id,service_id,problem_description,agreed_price)
                VALUES (:id,:service,'Repair',100)"""), {"id": self.bid, "service": self.service_id})
            await db.execute(text("""INSERT INTO service_execution_records(booking_id,started_at)
                VALUES (:id,clock_timestamp()-interval '10 minutes')"""), {"id": self.bid})
        await completion.request_completion(self.bid, self.provider)

    async def scalar(self, sql):
        async with self.session.begin() as db:
            return await db.scalar(text(sql), {"id": self.bid})

    async def open_session(self, key, summary, attempt):
        self.attempt = attempt
        self.checkout = stripe.StripeSession(id="cs_test_"+uuid4().hex, url="https://checkout.stripe.com/test",
            client_reference_id=str(attempt["id"]), status="open", payment_status="unpaid", mode="payment",
            livemode=False, currency="bdt", amount_total=summary.total_amount_poisha)
        return self.checkout

    async def refund_result(self, key, attempt):
        self.refund_data = dict(id="re_"+uuid4().hex, status="succeeded", amount=attempt["amount_poisha"],
            currency="bdt", payment_intent=attempt["original_payment_intent_id"],
            metadata={"booking_id": str(self.bid), "transaction_id": str(attempt["id"]),
                      "refund_request_id": str(attempt["refund_request_id"])})
        return stripe_refund_service.verify_refund(self.refund_data, attempt, 409)

    async def draft(self):
        row = await disputes.save_statement(self.bid, self.customer, self.body, [image()], self.storage)
        self.intent = row["intent_id"]
        return self.intent

    async def start(self, intent=None):
        async with self.session() as db:
            return await checkout_service.start_checkout(db, self.bid, self.customer.account_id, intent_id=intent)

    async def confirm(self, expired=False):
        metadata = {"booking_id": str(self.bid), "transaction_id": str(self.attempt["id"])}
        if self.attempt.get("intent_id"):
            metadata.update(checkout_purpose="dispute", dispute_intent_id=str(self.intent))
        obj = self.checkout.model_dump()
        obj.update(metadata=metadata, status="expired" if expired else "complete",
                   payment_status="unpaid" if expired else "paid", payment_intent="pi_"+uuid4().hex)
        event = dict(id="evt_"+uuid4().hex, created=int(time.time())+1, livemode=False,
                     type="checkout.session.expired" if expired else "checkout.session.completed", data={"object": obj})
        async with self.session() as db:
            self.assertEqual((await webhooks.process_webhook(db, event))["status"], "processed")
            self.assertEqual((await webhooks.process_webhook(db, event))["status"], "duplicate")



class SettlementTests(PaidBookingFixture):
    async def test_participant_api(self):
        app = FastAPI()
        app.include_router(booking_request_routes.router)
        app.include_router(payment_routes.router)
        app.state.supabase = self.storage

        async def db_session():
            async with self.session() as db:
                yield db

        app.dependency_overrides[get_db] = db_session
        account = self.customer
        app.dependency_overrides[get_current_user] = lambda: {
            "user_id": account.account_id, "role": account.account_type,
        }
        base = f"/api/booking-requests/{self.bid}"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            invalid = await client.post(base + "/dispute-intents", data={"description": "Unfinished"},
                files={"files": ("sample.png", b"\x89PNG\r\n\x1a\ntruncated", "image/png")})
            self.assertEqual(invalid.status_code, 400)
            self.bucket.upload.assert_not_awaited()
            result = await client.post(base + "/dispute-intents", data={"description": "Unfinished"})
            self.assertEqual(result.status_code, 200, result.text)
            self.intent = result.json()["intent_id"]
            url = f"{base}/dispute-intents/{self.intent}/checkout"
            account = self.provider
            self.assertEqual((await client.post(url)).status_code, 403)
            account = self.customer
            self.assertEqual((await client.post(url)).status_code, 200)
            await self.confirm()
            account = self.provider
            result = await client.post(f"{base}/disputes/{self.intent}/response", data={"explanation":"Confidential"},
                files={"files": ("sample.png", image_bytes(), "image/png")})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertIn("Confidential", (await client.get(base + "/disputes")).text)
            account = self.customer
            result = await client.get(base + "/disputes")
            entry, = result.json()["disputes"]
            self.assertNotIn("provider_response", entry)
            self.assertNotIn("provider_attachments", entry)
            self.assertNotIn("Confidential", result.text)
            self.assertNotIn("data:image", result.text)
            result = await client.get("/api/payments/transactions")
            self.assertTrue(result.json()["items"][0]["dispute_related"])
            result = await client.post(f"/api/payments/bookings/{self.bid}/refund-requests", json={"reason":"Test"})
            self.assertEqual(result.status_code, 409)

    async def test_signed_payment_and_invoice_delivery(self):
        await completion.verify_completion(self.bid, self.provider, "123456")
        await self.start()
        app = FastAPI()
        app.include_router(payment_routes.router)
        app.include_router(invoice_routes.router)
        app.state.queue_wake = asyncio.Event()

        async def db_session():
            async with self.session() as db:
                yield db

        app.dependency_overrides[get_db] = db_session
        account = self.customer
        app.dependency_overrides[get_current_user] = lambda: {
            "user_id": account.account_id, "role": account.account_type,
        }
        key = "whsec_" + uuid4().hex
        self.enterContext(patch.object(settings, "stripe_webhook_secret", SecretStr(key)))
        now = int(time.time())
        payload = self.checkout.model_dump()
        payload.update(status="complete", payment_status="paid", payment_intent="pi_" + uuid4().hex,
                       metadata={"booking_id": str(self.bid), "transaction_id": str(self.attempt["id"])})
        body = json.dumps({"id": "evt_" + uuid4().hex, "object": "event", "created": now,
                           "type": "checkout.session.completed", "livemode": False, "data": {"object": payload}})
        signature = hmac.digest(key.encode(), f"{now}.{body}".encode(), "sha256").hex()
        headers = {"Stripe-Signature": f"t={now},v1={signature}"}
        hook = "/api/payments/stripe/webhook"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:5000") as client:
            self.assertEqual((await client.post(hook, content=body+" ", headers=headers)).status_code, 400)
            self.assertFalse(app.state.queue_wake.is_set())
            for expected in ("processed", "duplicate"):
                result = await client.post(hook, content=body, headers=headers)
                self.assertEqual(result.json(), {"status": expected})
            self.assertTrue(app.state.queue_wake.is_set())
            invoice, = (await client.get("/api/invoices")).json()["items"]
            path = "/api/invoices/" + invoice["id"]
            self.assertEqual((await client.get(path + "/pdf")).status_code, 409)
            await worker.run_worker(once=True)
            pdf = await client.get(path + "/pdf")
            self.assertEqual(pdf.headers["content-type"], "application/pdf")
            self.assertTrue(pdf.content.startswith(b"%PDF-"))
            self.assertEqual((await client.get(path)).json()["email_status"], "accepted")
            account = BookingAccount(account_type="customer", account_id=uuid4())
            self.assertEqual((await client.get(path + "/pdf")).status_code, 404)
            self.assertEqual((await client.post(path + "/resend")).status_code, 404)
            account = self.provider
            self.assertEqual((await client.get(path + "/pdf")).status_code, 403)

    async def test_invoice_retry_limits(self):
        await completion.verify_completion(self.bid, self.provider, "123456")
        await self.start()
        await self.confirm()
        with patch.object(invoice_pdf_service, "render_invoice_pdf", side_effect=ValueError):
            for attempt in range(1, 6):
                await worker.run_worker(once=True)
                async with self.session() as db:
                    invoice_id = await db.scalar(text("SELECT id FROM invoices WHERE booking_id=:id"), {"id": self.bid})
                    details = await invoice_service.get_customer_invoice(db, self.customer.account_id, invoice_id)
                    self.assertEqual(details["pdf_status"], "failed")
                    self.assertEqual(details["pdf_next_attempt_at"] is not None, attempt < 5)
                if attempt < 5:
                    await self.scalar("""UPDATE invoices SET pdf_next_attempt_at=clock_timestamp()
                        WHERE booking_id=:id RETURNING id""")
        await worker.run_worker(once=True)
        self.assertEqual(await self.scalar("SELECT pdf_attempts FROM invoices WHERE booking_id=:id"), 5)
        self.assertEqual(await self.scalar("SELECT status FROM payments WHERE booking_id=:id"), "paid")

    async def test_normal(self):
        await self.draft()
        with self.assertRaises(HTTPException):
            await self.start()
        await completion.verify_completion(self.bid, self.provider, "123456")
        with self.assertRaises(HTTPException):
            await self.start(self.intent)
        await self.start()
        await self.confirm()
        await self.verify_finances(0, False)
        with self.assertRaises(HTTPException):
            await self.draft()

    async def test_duplicate_otp_and_payment_purpose(self):
        outcomes = await asyncio.gather(*(
            completion.verify_completion(self.bid, self.provider, "123456") for _ in range(2)
        ), return_exceptions=True)
        self.assertEqual([e.status_code for e in outcomes if isinstance(e, Exception)], [409])
        self.assertEqual(await self.scalar("""SELECT count(*) FROM booking_status_history
            WHERE booking_id=:id AND status='completed'"""), 1)
        await self.start()
        self.intent = uuid4()
        self.attempt = {**self.attempt, "intent_id": self.intent}
        with self.assertRaisesRegex(HTTPException, "purpose"):
            await self.confirm()
        self.assertEqual(await self.scalar("SELECT status FROM payments WHERE booking_id=:id"), "pending")

    async def test_race(self):
        await self.draft()
        outcomes = await asyncio.gather(self.start(self.intent),
            completion.verify_completion(self.bid, self.provider, "123456"), return_exceptions=True)
        self.assertEqual([e.status_code for e in outcomes if isinstance(e, Exception)], [409])
        if not isinstance(outcomes[0], Exception):
            # Close the winning checkout before another test's recovery worker can claim it.
            await self.confirm(expired=True)
            status = await completion.get_completion_status(self.bid, self.provider)
            self.assertFalse(status["dispute_active"])
            self.assertEqual(status["otp_status"], "invalidated")
            self.assertTrue(status["fresh_otp_allowed"] or status["resend_cooldown_seconds"] > 0)

    async def test_expiration_and_ownership(self):
        intent = await self.draft()
        other = BookingAccount(account_type="customer", account_id=uuid4())
        with self.assertRaises(HTTPException):
            await disputes.current_draft(self.bid, other)
        self.assertEqual((await disputes.current_draft(self.bid, self.customer))["intent_id"], intent)
        await self.scalar("""UPDATE booking_dispute_intents SET created_at=clock_timestamp()-interval '2 days',
            expires_at=clock_timestamp()-interval '1 minute' WHERE booking_id=:id RETURNING intent_id""")
        async with self.session() as db:
            await worker.recover_checkout(db)
        self.assertIsNone(await disputes.current_draft(self.bid, self.customer))
        self.assertTrue((await completion.get_completion_status(self.bid, self.provider))["verification_allowed"])

    async def test_late_payment_and_response_deadline(self):
        self.open.side_effect = HTTPException(503, "Timeout")
        with self.assertRaises(HTTPException):
            await self.start(await self.draft())
        await self.scalar("""UPDATE booking_dispute_intents SET created_at=clock_timestamp()-interval '1 hour',
            expires_at=clock_timestamp()-interval '1 minute' WHERE booking_id=:id RETURNING intent_id""")
        self.open.side_effect = self.open_session
        async with self.session() as db:
            await worker.recover_checkout(db)
        self.assertEqual(self.open.await_args_list[0].args[2]["id"], self.attempt["id"])
        await self.confirm()
        await self.scalar("""UPDATE booking_disputes SET created_at=clock_timestamp()-interval '48 hours'
            WHERE booking_id=:id RETURNING dispute_id""")
        with self.assertRaises(HTTPException):
            await disputes.save_statement(self.bid, self.provider, self.body, [], None, dispute_id=self.intent)
        await disputes.start_dispute_review(self.admin, self.intent)
        await self.decide("no_refund")

    async def test_close(self):
        self.open.side_effect = stripe.CheckoutRejected()
        with self.assertRaisesRegex(HTTPException, "rejected"):
            await self.start(await self.draft())
        self.open.side_effect = self.open_session
        await self.start(await self.draft())
        await self.confirm(expired=True)
        await self.start(await self.draft())
        with patch.object(stripe, "expire_checkout", return_value=self.checkout.model_copy(update={"status":"expired"})):
            async with self.session() as db:
                await checkout_service.cancel_checkout(db, self.bid, self.customer.account_id, self.checkout.id)
        self.assertFalse((await completion.get_completion_status(self.bid, self.provider))["dispute_active"])

    async def review(self):
        await self.start(await self.draft())
        with self.assertRaises(HTTPException):
            await completion.verify_completion(self.bid, self.provider, "123456")
        settings.provider_commission_bps = 2000
        await self.confirm()
        for table in ("provider_earnings", "invoices"):
            self.assertFalse(await self.scalar(f"SELECT count(*) FROM {table} WHERE booking_id=:id"))
        with self.assertRaises(HTTPException):
            await disputes.start_dispute_review(self.admin, self.intent)
        with self.assertRaises(HTTPException):
            await disputes.save_statement(self.bid, self.customer, self.body, [], None, dispute_id=self.intent)
        with self.assertRaises(HTTPException):
            await disputes.list_booking_disputes(self.bid, BookingAccount(account_type="provider", account_id=uuid4()), self.storage)
        with self.assertRaises(HTTPException):
            await disputes.get_admin_dispute(self.customer, self.intent, self.storage)
        private = SubmitBookingDispute(description="Private explanation")
        await disputes.save_statement(self.bid, self.provider, private, [image()], self.storage, dispute_id=self.intent)
        with self.assertRaises(HTTPException):
            await disputes.save_statement(self.bid, self.provider, private, [], None, dispute_id=self.intent)
        public = await disputes.list_booking_disputes(self.bid, self.customer, self.storage)
        serialized = BookingDisputes.model_validate(public).model_dump_json(exclude_unset=True)
        self.assertNotIn("provider_response\"", serialized.replace("awaiting_provider_response", ""))
        self.assertNotIn("Private explanation", serialized)
        self.bucket.download.assert_not_awaited()
        with self.assertRaises(HTTPException):
            await sign_problem_image(self.bucket, self.bucket.upload.await_args.args[0])
        AdminDisputePage.model_validate(await disputes.list_admin_disputes(self.admin, "pending", page=1, limit=20))
        detail = await disputes.start_dispute_review(self.admin, self.intent, self.storage)
        AdminBookingDispute.model_validate(detail)
        self.assertEqual(detail["provider_response"], private.description)
        self.assertTrue(detail["provider_attachments"][0]["url"].startswith("data:image/"))
        self.assertEqual(detail["partial_limit_poisha"], 9000)

    async def decide(self, resolution, amount=None):
        body = ResolveBookingDispute(resolution=resolution, resolution_note="Reviewed", amount_poisha=amount)
        return await disputes.resolve_dispute(self.admin, self.intent, body, self.storage)

    async def test_no_refund(self):
        await self.review()
        await self.decide("no_refund")
        with self.assertRaises(HTTPException):
            await self.decide("full_refund")
        await self.verify_finances(0)

    async def test_partial(self):
        await self.review()
        with self.assertRaises(HTTPException):
            await self.decide("partial_refund", 9001)
        await self.decide("partial_refund", 3456)
        event = {"id": "evt_"+uuid4().hex, "type": "refund.updated", "data": {"object": self.refund_data}}
        async with self.session() as db:
            await webhooks.process_webhook(db, event)
            self.assertEqual((await webhooks.process_webhook(db, event))["status"], "duplicate")
        await self.verify_finances(3456)

    async def test_full_recovery(self):
        await self.review()
        async def failed(key, attempt):
            result = await self.refund_result(key, attempt)
            return result.model_copy(update={"status": "failed"})
        self.refund.side_effect = failed
        decision = await self.decide("full_refund")
        self.assertEqual(decision["refund_status"], "failed")
        self.assertEqual(await self.scalar("SELECT status FROM bookings WHERE booking_id=:id"), "awaiting_otp")
        self.refund.side_effect = HTTPException(503, "uncertain")
        async with self.session() as db:
            with self.assertRaises(HTTPException):
                await refunds.process_request(db, decision["refund_request_id"])
            self.refund.side_effect = self.refund_result
            await refunds.process_request(db, decision["refund_request_id"])
            await refunds.process_request(db, decision["refund_request_id"])
            self.assertEqual(self.refund.await_count, 3)
            self.assertEqual(self.refund.await_args_list[-1].args[1]["id"], self.refund.await_args_list[-2].args[1]["id"])
        await self.verify_finances(11500)

    async def verify_finances(self, amount, settled=True):
        self.assertEqual(await self.scalar("SELECT count(*) FROM otps WHERE booking_id=:id AND status='verified'"), int(not settled))
        self.assertEqual(await self.scalar("SELECT count(*) FROM booking_status_history WHERE booking_id=:id AND admin_id IS NOT NULL"), int(settled))
        async with self.session() as db:
            await review_service.create_review(self.bid, 4, "Review after completion",
                {"role": "customer", "user_id": self.customer.account_id}, db)
        method = (await completion.get_completion_status(self.bid, self.provider))["completion_method"]
        self.assertEqual(method, "admin_settlement" if settled else "otp")
        history = await bookings.get_booking_history(self.bid, self.customer)
        self.assertEqual(history["history"][-1]["changed_by"], "admin" if settled else "provider")
        await bookings.get_booking_progress(self.bid, self.provider)
        await bookings.get_customer_booking_notifications(self.customer)
        async with self.session() as db:
            self.assertEqual(await service_payment_verification.read_verified_payment(db, self.bid), amount == 0)
            job = await earnings.get_job(db, self.provider.account_id, self.bid)
            EarningsJobDetail.model_validate(job)
            categories = await earnings.get_categories(db, self.provider.account_id, EarningsFilters(), 10)
            self.assertEqual(categories["items"][0]["net_poisha"], job["net_poisha"])
            series = await earnings.get_series(db, self.provider.account_id, EarningsFilters(), "day")
            self.assertEqual(series["items"][0]["net_poisha"], job["net_poisha"])
            self.assertEqual(job["net_poisha"], max(0, 9000-amount))
            self.assertEqual(job["categories"][0]["net_poisha"], job["net_poisha"])
            self.assertEqual(job["recognized_at"], job["completed_at" if settled else "paid_at"])
            csv = "".join([part async for part in earnings.stream_csv(db, self.provider.account_id, EarningsFilters())])
            self.assertIn(str(self.bid), csv)
            page = await invoice_service.list_customer_invoices(db, self.customer.account_id, 1, 10)
            invoice, = page["items"]
            InvoiceDetails.model_validate(await invoice_service.get_customer_invoice(db, self.customer.account_id, invoice["id"]))
            with self.assertRaises(HTTPException):
                await invoice_service.get_customer_invoice(db, uuid4(), invoice["id"])
            self.assertEqual(invoice["net_paid_poisha"], 11500-amount)
        async with self.session() as db:
            await invoice_pdf_service.claim_invoice(db)
        await self.scalar("""UPDATE invoices SET pdf_claimed_at=clock_timestamp()-interval '4 minutes'
            WHERE pdf_status='rendering' RETURNING id""")
        for _ in range(5):
            await worker.run_worker(once=True)
        self.assertEqual(await self.scalar("""SELECT count(*) FROM invoices i JOIN invoice_email_attempts a
            ON a.invoice_id=i.id WHERE i.booking_id=:id AND i.pdf_status='ready' AND a.status='accepted'"""), 1)
        if amount:
            self.assertTrue(any(f"{amount//100}.{amount%100:02d}" in call.kwargs["text_content"] for call in self.send.await_args_list))
