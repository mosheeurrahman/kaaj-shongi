"""Exercise manual review with the real booking ledger and private, fictional image fixtures."""
import asyncio
from io import BytesIO
from uuid import uuid4

import httpx
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import text

from test_settlement import PaidBookingFixture
from app.core.dependencies import get_current_admin, get_current_user
from app.database import get_db
from app.routes import verification_routes
from app.schemas.booking_dispute_schema import ResolveBookingDispute
from app.services import booking_completion_service as completion, booking_dispute_service as disputes


BASE = "/api/provider/verification"
ADMIN = "/api/admin/verifications"


class VerificationTests(PaidBookingFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.addAsyncCleanup(self.disable_fixture_invoices)
        app = FastAPI()
        app.include_router(verification_routes.router)
        app.state.supabase = self.storage
        self.user = {"role": "provider", "user_id": self.provider.account_id}

        async def db_session():
            async with self.session() as db:
                yield db

        app.dependency_overrides[get_db] = db_session
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.app = app
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:5000",
        ))
        image = BytesIO()
        Image.new("RGB", (32, 32), color="blue").save(image, format="PNG")
        self.document = ("fictional.png", image.getvalue(), "image/png")
        self.files = {"identity": self.document, "certificate": self.document}

    async def disable_fixture_invoices(self):
        # Keep these synthetic jobs out of subsequent PDF worker test runs.
        async with self.session.begin() as db:
            await db.execute(text("""
                UPDATE invoices SET pdf_next_attempt_at=NULL
                WHERE pdf_status='pending' AND booking_id IN (
                    SELECT booking_id FROM bookings WHERE provider_id=:provider
                )
            """), {"provider": self.provider.account_id})

    async def status(self):
        response = await self.client.get(BASE)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def submit(self):
        return await self.client.post(BASE + "/applications", files=self.files)

    async def paid_jobs(self):
        async with self.session.begin() as db:
            await db.execute(text("""UPDATE providers SET phone_no='12345',address='Test',bio='Repair',
                profile_pic_path='sample.png' WHERE id=:id"""), {"id": self.provider.account_id})
        for i in range(5):
            if i:
                await self.new_booking(f"2026-01-0{4+i}")
            await completion.verify_completion(self.bid, self.provider, "123456")
            await self.start()
            await self.confirm()
            if i == 3:
                self.assertEqual((await self.status())["eligibility"]["completed_jobs"], 4)
            await self.scalar("""INSERT INTO reviews(booking_id,customer_id,provider_id,rating,comment)
                SELECT booking_id,customer_id,provider_id,4,'Fixture review' FROM bookings
                WHERE booking_id=:id RETURNING review_id""")

    async def test_thresholds_and_exclusions(self):
        missing = (await self.status())["eligibility"]["missing_fields"]
        self.assertEqual(set(missing), {"phone_no", "address", "bio", "profile_pic_path"})
        self.assertEqual((await self.submit()).status_code, 409)
        self.bucket.upload.assert_not_awaited()
        await self.paid_jobs()
        metrics = (await self.status())["eligibility"]
        self.assertEqual((metrics["eligible"], metrics["average_rating"], metrics["completed_jobs"]), (True, 4, 5))
        await self.scalar("UPDATE reviews SET rating=3 WHERE booking_id=:id RETURNING review_id")
        self.assertFalse((await self.status())["eligibility"]["eligible"])
        self.assertEqual((await self.submit()).status_code, 409)
        await self.scalar("UPDATE reviews SET rating=4 WHERE booking_id=:id RETURNING review_id")
        await self.scalar("""INSERT INTO booking_disputes(booking_id,customer_id,provider_id,description)
            SELECT booking_id,customer_id,provider_id,'Unresolved legacy dispute' FROM bookings
            WHERE booking_id=:id RETURNING dispute_id""")
        self.assertEqual((await self.status())["eligibility"]["completed_jobs"], 4)
        for day, decision, amount, count in [
            ("2026-01-10", "full_refund", None, 4), ("2026-01-11", "partial_refund", 100, 5),
        ]:
            await self.new_booking(day)
            await self.start(await self.draft())
            await self.confirm()
            self.assertEqual((await self.status())["eligibility"]["completed_jobs"], 4)
            await disputes.save_statement(self.bid, self.provider, self.body, [], None, dispute_id=self.intent)
            await disputes.start_dispute_review(self.admin, self.intent)
            await disputes.resolve_dispute(self.admin, self.intent, ResolveBookingDispute(
                resolution=decision, resolution_note="Fixture settlement", amount_poisha=amount,
            ))
            self.assertEqual((await self.status())["eligibility"]["completed_jobs"], count)

    async def test_submission_and_audited_review(self):
        await self.paid_jobs()
        self.assertEqual((await self.client.get(ADMIN)).status_code, 401)
        duplicate = [*self.files.items(), ("identity", self.document)]
        response = await self.client.post(BASE + "/applications", files=duplicate)
        self.assertEqual(response.status_code, 400)
        files = self.files.copy()
        for content in (b"fake", b"\x89PNG\r\n\x1a\ntruncated", b"0" * (5*1024*1024+1)):
            files["identity"] = ("bad.png", content, "image/png")
            response = await self.client.post(BASE + "/applications", files=files)
            self.assertEqual(response.status_code, 400)
        self.storage.storage.get_bucket.return_value.public = True
        self.assertEqual((await self.submit()).status_code, 503)
        self.storage.storage.get_bucket.return_value.public = False
        self.bucket.upload.assert_not_awaited()
        self.send.reset_mock()
        self.send.side_effect = TimeoutError()
        results = await asyncio.gather(self.submit(), self.submit())
        self.assertEqual(sorted(r.status_code for r in results), [201, 409])
        first = next(r.json()["id"] for r in results if r.status_code == 201)
        self.assertEqual((await self.submit()).status_code, 409)
        self.assertEqual((await self.client.post(BASE + "/subscriptions/checkout")).status_code, 409)
        admin_path = f"{ADMIN}/{first}"
        owner_path = f"{BASE}/applications/{first}/documents/identity"
        # The provider session alone must not grant access through admin routes.
        self.assertEqual((await self.client.get(admin_path + "/documents/identity")).status_code, 401)
        self.assertEqual((await self.client.patch(admin_path, json={"decision":"approve"})).status_code, 401)
        self.app.dependency_overrides[get_current_admin] = lambda: {"role": "admin", "user_id": self.admin.account_id}
        self.user["user_id"] = uuid4()
        self.assertEqual((await self.client.get(owner_path)).status_code, 404)
        self.user["role"] = "customer"
        self.assertEqual((await self.client.get(owner_path)).status_code, 403)
        self.bucket.download.assert_not_awaited()
        self.user = {"role": "provider", "user_id": self.provider.account_id}
        self.bucket.download.return_value = self.document[1]
        for path in (owner_path, admin_path + "/documents/identity"):
            response = await self.client.get(path)
            self.assertEqual(response.content, self.document[1])
            self.assertIn("no-store", response.headers["cache-control"])
        self.bucket.create_signed_url.assert_not_awaited()
        self.assertEqual((await self.client.patch(admin_path, json={"decision":"reject","reason":"   "})).status_code, 422)
        decision = await self.client.patch(admin_path, json={"decision":"reject","reason":"Image blurred"})
        self.assertEqual(decision.status_code, 200, decision.text)
        self.files["trade_license"] = self.document
        second = (await self.submit()).json()["id"]
        self.assertNotEqual(first, second)
        self.assertEqual((await self.client.get(owner_path)).status_code, 200)
        admin_path = f"{ADMIN}/{second}"
        self.assertEqual((await self.client.patch(admin_path, json={"decision":"approve"})).status_code, 200)
        data = await self.status()
        self.assertFalse(data["is_verified"])
        self.assertEqual([a["status"] for a in data["applications"]], ["approved", "rejected"])
        self.assertEqual(len(data["applications"][0]["documents"]), 3)
        self.assertNotIn("identity_path", data["applications"][0])
        self.assertEqual((await self.client.patch(admin_path, json={"decision":"revoke"})).status_code, 422)
        revoked = await self.client.patch(admin_path, json={"decision":"revoke","reason":"Invalid certificate"})
        self.assertEqual(revoked.status_code, 200)
        history = (await self.client.get(admin_path)).json()["application"]["history"]
        self.assertEqual([e["status"] for e in history], ["pending","approved","revoked"])
        self.assertEqual(history[-1]["admin_id"], str(self.admin.account_id))
        page = (await self.client.get(ADMIN + "?status=revoked&limit=1")).json()
        self.assertGreaterEqual(page["counts"]["revoked"], 1)
        self.assertEqual(page["items"][0]["status"], "revoked")
        self.assertEqual(self.send.await_count, 5)
