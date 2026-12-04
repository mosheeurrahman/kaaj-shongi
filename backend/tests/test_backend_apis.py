import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
import jwt
from sqlalchemy import text


if os.environ.get("KAAJ_DISPOSABLE_TEST_CLUSTER") != "1":
    raise RuntimeError("Run these tests with run_postgres_tests.py to start a disposable database.")

from app.core.security import create_access_token
from app.database import engine
from app.main import app


PNG = b"\x89PNG\r\n\x1a\nintegration-test"
DRIVE_ONE = "https://drive.google.com/drive/folders/one"
DRIVE_TWO = "https://drive.google.com/drive/folders/two"


class TestStorage:
    """In-memory replacement for remote storage only. API sessions use real PostgreSQL."""

    def __init__(self):
        self.objects = set()
        self.uploads = []
        self.removals = []
        self.signs = []
        self.fail_upload_number = None
        self.fail_remove = False
        self.fail_sign = False

    def from_(self, bucket_name):
        if bucket_name != "problem_image":
            raise AssertionError(bucket_name)
        return self

    async def upload(self, path, content, options):
        self.uploads.append(path)
        self.objects.add(path)
        if len(self.uploads) == self.fail_upload_number:
            raise httpx.ReadTimeout("simulated storage failure after writing")

    async def remove(self, paths):
        self.removals.append(list(paths))
        if self.fail_remove:
            raise httpx.ReadTimeout("simulated cleanup failure")
        self.objects.difference_update(paths)

    async def create_signed_urls(self, paths, ttl):
        self.signs.append((list(paths), ttl))
        if self.fail_sign:
            raise httpx.ReadTimeout("simulated signing failure")
        return [
            {
                "path": path,
                "signedURL": f"https://storage.example.test/{path}?attempt={len(self.signs)}",
                "error": None if path in self.objects else "missing",
            }
            for path in reversed(paths)
        ]


class BackendAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine.echo = False
        self.storage = TestStorage()
        app.state.supabase = SimpleNamespace(storage=self.storage)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        self.addAsyncCleanup(engine.dispose)
        self.addAsyncCleanup(self.client.aclose)
        self.customer, self.other_customer, self.provider, self.other_provider = (
            uuid4() for _ in range(4)
        )
        self.category, self.service, self.second_service, self.inactive, self.foreign_service = (
            uuid4() for _ in range(5)
        )
        async with engine.begin() as db:
            for customer in (self.customer, self.other_customer):
                await db.execute(
                    text("INSERT INTO customers (id, name, email, password_hash) "
                         "VALUES (:id, 'Customer', :email, 'fixture')"),
                    {"id": customer, "email": f"{customer}@example.test"},
                )
            for provider in (self.provider, self.other_provider):
                await db.execute(
                    text("INSERT INTO providers (id, name, email, phone_no, address, password_hash) "
                         "VALUES (:id, 'Provider', :email, '012345', 'Existing address', 'fixture')"),
                    {"id": provider, "email": f"{provider}@example.test"},
                )
            await db.execute(
                text("INSERT INTO categories (id, name) VALUES (:id, :name)"),
                {"id": self.category, "name": f"Test fixture {self.category}"},
            )
            for service, provider, name, price, active in (
                (self.service, self.provider, "Repair", "100.10", True),
                (self.second_service, self.provider, "Inspection", "50.00", True),
                (self.inactive, self.provider, "Inactive", "3.00", False),
                (self.foreign_service, self.other_provider, "Other service", "4.00", True),
            ):
                await db.execute(
                    text("""
                        INSERT INTO services (service_id, provider_id, category_id, service_name, price, active)
                        VALUES (:service, :provider, :category, :name, :price, :active)
                    """),
                    {"service": service, "provider": provider, "category": self.category,
                     "name": name, "price": Decimal(price), "active": active},
                )
        self.customer_headers = await self.sign_in(self.customer, "customer")
        self.other_customer_headers = await self.sign_in(self.other_customer, "customer")
        self.provider_headers = await self.sign_in(self.provider, "provider")
        self.other_provider_headers = await self.sign_in(self.other_provider, "provider")

    async def sign_in(self, account, role):
        account_column = "customer_id" if role == "customer" else "provider_id"
        session_id = uuid4()
        async with engine.begin() as db:
            await db.execute(
                text(f"""
                    INSERT INTO sessions (session_id, {account_column}, refresh_token_hash, expires_at)
                    VALUES (:sid, :account, :refresh, NOW() + INTERVAL '1 day')
                """),
                {"sid": session_id, "account": account, "refresh": str(session_id)},
            )
        return {"Authorization": f"Bearer {create_access_token(str(account), role, str(session_id))}"}

    async def quote(self, services=None, headers=None):
        result = await self.client.post(
            "/api/bookings/quote",
            headers=headers or self.customer_headers,
            json={"service_ids": [str(service) for service in (services or [self.service])]},
        )
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def booking_body(self, quote, services=None):
        return {
            "appointment_at": "2031-03-01T09:00:00+06:00",
            "service_address": "Example address",
            "services": [
                {"service_id": str(service), "problem_description": "Example problem"}
                for service in (services or [self.service])
            ],
            "quote_token": quote["quote_token"],
        }

    async def confirm(self, payload, key="test-key", headers=None):
        return await self.client.post(
            "/api/bookings", json=payload,
            headers={**(headers or self.customer_headers), "Idempotency-Key": key},
        )

    async def new_booking(self):
        result = await self.confirm(self.booking_body(await self.quote()))
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["booking_id"]

    async def execute(self, sql, **parameters):
        async with engine.begin() as db:
            return await db.execute(text(sql), parameters)

    async def booking_count(self):
        result = await self.execute(
            "SELECT COUNT(*) FROM bookings WHERE customer_id = :customer", customer=self.customer
        )
        return result.scalar_one()

    async def test_quote_confirmation_and_historical_amounts(self):
        quote = await self.quote()
        self.assertEqual(
            [quote[k] for k in ("subtotal", "platform_fee", "tax_amount", "total_amount")],
            ["100.10", "5.01", "10.01", "115.12"],
        )
        claims = jwt.decode(quote["quote_token"], options={"verify_signature": False})
        self.assertEqual(claims["type"], "booking_quote")
        self.assertEqual(claims["sub"], str(self.customer))
        self.assertEqual(claims["pricing"]["service_prices"], {str(self.service): "100.10"})
        ttl = claims["exp"] - datetime.now(timezone.utc).timestamp()
        self.assertGreater(ttl, 590)
        self.assertLessEqual(ttl, 600)
        invalid_bearer = await self.client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {quote['quote_token']}"}
        )
        self.assertEqual(invalid_bearer.status_code, 401)
        created = await self.confirm(self.booking_body(quote))
        self.assertEqual(created.status_code, 200, created.text)
        booking = created.json()
        self.assertEqual(booking["status"], "pending")
        await self.execute("UPDATE services SET price = 8 WHERE service_id = :id", id=self.service)
        detail = await self.client.get(f"/api/bookings/{booking['booking_id']}", headers=self.provider_headers)
        estimate = await self.client.post(
            "/api/bookings/estimate", headers=self.customer_headers,
            json={"booking_id": booking["booking_id"]},
        )
        history = await self.client.get("/api/customers/me/bookings", headers=self.customer_headers)
        self.assertEqual([detail.status_code, estimate.status_code, history.status_code], [200] * 3)
        for data in (booking, detail.json(), estimate.json(), history.json()["bookings"][0]):
            for field in ("subtotal", "platform_fee", "tax_amount", "total_amount"):
                self.assertEqual(Decimal(str(data[field])), Decimal(quote[field]))
            self.assertEqual(Decimal(str(data["services"][0]["agreed_price"])), Decimal("100.10"))

    async def test_quote_rejects_bad_selections_and_wrong_role(self):
        for services, status in (
            ([self.service, self.service], 400),
            ([self.inactive], 404),
            ([uuid4()], 404),
            ([self.service, self.foreign_service], 400),
        ):
            result = await self.client.post(
                "/api/bookings/quote", headers=self.customer_headers,
                json={"service_ids": [str(item) for item in services]},
            )
            self.assertEqual(result.status_code, status, result.text)
        result = await self.client.post(
            "/api/bookings/quote", headers=self.provider_headers,
            json={"service_ids": [str(self.service)]},
        )
        self.assertEqual(result.status_code, 403)

    async def test_booking_rejects_invalid_stale_and_wrong_session_quotes(self):
        quote = await self.quote([self.service, self.second_service])
        payload = self.booking_body(quote, [self.service, self.second_service])
        missing_header = await self.client.post("/api/bookings", headers=self.customer_headers, json=payload)
        self.assertEqual(missing_header.status_code, 422)
        without_quote = {key: value for key, value in payload.items() if key != "quote_token"}
        self.assertEqual((await self.confirm(without_quote, "missing")).status_code, 422)
        self.assertEqual((await self.confirm(payload, "invalid key")).status_code, 422)
        tampered = {**payload, "quote_token": quote["quote_token"].rsplit(".", 1)[0] + ".invalid"}
        self.assertEqual((await self.confirm(tampered, "tampered")).status_code, 422)
        self.assertEqual((await self.confirm(self.booking_body(quote), "selection")).status_code, 422)
        self.assertEqual((await self.confirm(payload, "other", self.other_customer_headers)).status_code, 403)
        new_session = await self.sign_in(self.customer, "customer")
        self.assertEqual((await self.confirm(payload, "session", new_session)).status_code, 403)
        await self.execute("UPDATE services SET price = price + 1 WHERE service_id = :id", id=self.service)
        await self.execute("UPDATE services SET price = price - 1 WHERE service_id = :id", id=self.second_service)
        self.assertEqual((await self.confirm(payload, "stale")).status_code, 409)
        latest = self.booking_body(await self.quote())
        await self.execute("UPDATE services SET active = FALSE WHERE service_id = :id", id=self.service)
        self.assertEqual((await self.confirm(latest, "deactivated")).status_code, 409)
        self.assertEqual(await self.booking_count(), 0)

    async def test_replay_survives_quote_expiry_and_returns_original_response(self):
        quote = await self.quote()
        claims = jwt.decode(quote["quote_token"], options={"verify_signature": False})
        payload = self.booking_body(quote)
        first = await self.confirm(payload, "expiry")
        self.assertEqual(first.status_code, 200, first.text)
        await self.execute("UPDATE services SET service_name = 'Renamed' WHERE service_id = :id", id=self.service)
        headers = await self.sign_in(self.customer, "customer")
        future = datetime.fromtimestamp(claims["exp"], tz=timezone.utc) + timedelta(seconds=1)
        # Move token validation past the original quote expiry but within the access token lifetime.
        with patch("jwt.api_jwt.datetime", wraps=datetime) as clock:
            clock.now.return_value = future
            expired = await self.confirm(payload, "expired")
            replay = await self.confirm(payload, "expiry", headers)
        self.assertEqual(expired.status_code, 409, expired.text)
        self.assertEqual(expired.json()["detail"], "Booking quote expired")
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(await self.booking_count(), 1)

    async def test_concurrent_registration_and_different_payload_conflict(self):
        payload = self.booking_body(await self.quote())
        results = await asyncio.gather(*(self.confirm(payload, "same-key") for _ in range(8)))
        self.assertEqual([result.status_code for result in results], [200] * 8, [r.text for r in results])
        self.assertEqual(len({result.json()["booking_id"] for result in results}), 1)
        self.assertEqual(await self.booking_count(), 1)
        booking_id = results[0].json()["booking_id"]
        for table in ("booking_items", "booking_status_history"):
            count = await self.execute(
                f"SELECT COUNT(*) FROM {table} WHERE booking_id = :id", id=booking_id
            )
            self.assertEqual(count.scalar_one(), 1)
        changed = await self.confirm({**payload, "service_address": "Different"}, "same-key")
        self.assertEqual(changed.status_code, 409)
        competing = await asyncio.gather(
            self.confirm(payload, "race"),
            self.confirm({**payload, "service_address": "Different"}, "race"),
        )
        self.assertEqual(sorted(result.status_code for result in competing), [200, 409])
        self.assertEqual(await self.booking_count(), 2)

    async def test_booking_rollback_keeps_key_bound_and_allows_same_request_retry(self):
        payload = self.booking_body(await self.quote())
        await self.execute(
            "ALTER TABLE booking_idempotency ADD CONSTRAINT test_abort_booking "
            "CHECK (response_body IS NULL) NOT VALID"
        )
        try:
            failed = await self.confirm(payload, "retry")
            self.assertEqual(failed.status_code, 500)
            self.assertEqual(await self.booking_count(), 0)
        finally:
            await self.execute("ALTER TABLE booking_idempotency DROP CONSTRAINT test_abort_booking")
        changed = await self.confirm({**payload, "service_address": "Different"}, "retry")
        self.assertEqual(changed.status_code, 409)
        retried = await self.confirm(payload, "retry")
        self.assertEqual(retried.status_code, 200, retried.text)
        self.assertEqual(await self.booking_count(), 1)

    async def attachment_url(self):
        return f"/api/bookings/{await self.new_booking()}/attachments"

    async def upload(self, url, headers=None, files=None):
        return await self.client.post(
            url, headers=headers or self.customer_headers,
            data={"service_id": str(self.service)},
            files=files or [("files", ("one.png", PNG, "image/png")), ("files", ("two.png", PNG, "image/png"))],
        )

    async def retrieve(self, url, headers=None, service=None):
        return await self.client.get(
            url, headers=headers or self.customer_headers,
            params={"service_id": str(service or self.service)},
        )

    async def test_upload_and_signed_retrieval_ownership_and_freshness(self):
        url = await self.attachment_url()
        empty = await self.retrieve(url)
        self.assertEqual(empty.json()["attachments"], [])
        self.assertEqual(self.storage.signs, [])
        upload = await self.upload(url)
        self.assertEqual(upload.status_code, 200, upload.text)
        paths = upload.json()["attachment_paths"]
        self.assertEqual(len(paths), 2)
        for headers in (self.other_customer_headers, self.other_provider_headers):
            self.assertEqual((await self.retrieve(url, headers)).status_code, 404)
        self.assertEqual((await self.retrieve(url, service=self.foreign_service)).status_code, 404)
        self.assertEqual(self.storage.signs, [])
        customer = await self.retrieve(url)
        provider = await self.retrieve(url, self.provider_headers)
        self.assertEqual([customer.status_code, provider.status_code], [200, 200])
        self.assertEqual(customer.headers["Cache-Control"], "no-store")
        self.assertEqual(customer.json()["expires_in"], 60)
        self.assertEqual([item["attachment_path"] for item in customer.json()["attachments"]], paths)
        self.assertNotEqual(customer.json()["attachments"], provider.json()["attachments"])
        self.assertEqual(self.storage.signs, [(paths, 60), (paths, 60)])
        self.storage.objects.remove(paths[0])
        self.assertEqual((await self.retrieve(url)).status_code, 502)
        self.storage.fail_sign = True
        self.assertEqual((await self.retrieve(url)).json(), {"detail": "Could not sign problem images"})

    async def test_upload_validation_and_ownership(self):
        url = await self.attachment_url()
        for files in (
            [("files", ("bad.png", b"bad", "image/png"))],
            [("files", ("big.png", PNG + bytes(5 * 1024 * 1024), "image/png"))],
            [("files", ("one.png", PNG, "image/jpeg"))],
            [("files", ("one.png", PNG, "image/png"))] * 6,
        ):
            self.assertEqual((await self.upload(url, files=files)).status_code, 400)
        self.assertEqual((await self.upload(url, headers=self.other_customer_headers)).status_code, 404)
        self.assertEqual((await self.upload(url, headers=self.provider_headers)).status_code, 403)
        await self.execute(
            "UPDATE bookings SET status = 'accepted' WHERE booking_id = :id",
            id=url.split("/")[-2],
        )
        self.assertEqual((await self.upload(url)).status_code, 409)
        self.assertEqual(self.storage.uploads, [])

    async def test_upload_partial_failure_and_cleanup_failure(self):
        url = await self.attachment_url()
        self.storage.fail_upload_number = 2
        failed = await self.upload(url)
        self.assertEqual(failed.status_code, 502, failed.text)
        self.assertEqual(self.storage.removals, [self.storage.uploads])
        self.assertEqual(self.storage.objects, set())
        self.assertEqual((await self.retrieve(url)).json()["attachments"], [])
        self.storage.fail_upload_number = 3
        self.storage.fail_remove = True
        with self.assertLogs("app.routes.booking_routes", level="WARNING"):
            failed = await self.upload(url)
        self.assertEqual(failed.json(), {"detail": "Problem image upload failed"})
        self.assertEqual((await self.retrieve(url)).json()["attachments"], [])

    async def test_database_write_failure_cleans_up_uploaded_objects(self):
        url = await self.attachment_url()
        await self.execute(
            "ALTER TABLE booking_items ADD CONSTRAINT test_abort_attachment "
            "CHECK (cardinality(attachment_paths) = 0) NOT VALID"
        )
        try:
            result = await self.upload(url)
            self.assertEqual(result.status_code, 500)
            self.assertEqual(len(self.storage.uploads), 2)
            self.assertEqual(self.storage.removals, [self.storage.uploads])
            self.assertEqual(self.storage.objects, set())
            self.assertEqual((await self.retrieve(url)).json()["attachments"], [])
        finally:
            await self.execute("ALTER TABLE booking_items DROP CONSTRAINT test_abort_attachment")

    async def test_provider_inventory_and_profile(self):
        url = "/api/providers/me/services"
        self.assertEqual((await self.client.get(url, headers=self.customer_headers)).status_code, 403)
        inventory = await self.client.get(url, headers=self.provider_headers)
        self.assertEqual(inventory.status_code, 200, inventory.text)
        self.assertEqual({row["service_id"] for row in inventory.json()},
                         {str(self.service), str(self.second_service), str(self.inactive)})
        inactive = await self.client.get(url, headers=self.provider_headers, params={"active": "false"})
        self.assertEqual([row["service_id"] for row in inactive.json()], [str(self.inactive)])
        self.assertEqual((await self.client.patch(
            "/api/providers/me", json={"name": "Customer"}, headers=self.customer_headers
        )).status_code, 403)
        profile = await self.client.patch(
            "/api/providers/me", headers=self.provider_headers,
            json={"name": "  Updated provider  ", "phone_no": None, "bio": "Local repair"},
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["name"], "Updated provider")
        self.assertIsNone(profile.json()["phone_no"])
        self.assertEqual(profile.json()["address"], "Existing address")
        self.assertEqual(profile.json()["email"], f"{self.provider}@example.test")
        for invalid in ({}, {"email": "different@example.test"}, {"name": None},
                        {"name": "   "}, {"phone_no": "1" * 26}):
            rejected = await self.client.patch(
                "/api/providers/me", headers=self.provider_headers, json=invalid
            )
            self.assertEqual(rejected.status_code, 422, rejected.text)
        other = await self.client.get(f"/api/marketplace/providers/{self.other_provider}")
        self.assertEqual(other.status_code, 200, other.text)
        self.assertEqual(other.json()["phone_no"], "012345")

    async def test_portfolio_replacement_public_shape_and_concurrent_writers(self):
        url = f"/api/services/{self.service}/portfolio"
        self.assertEqual((await self.client.put(
            url, headers=self.provider_headers, json={"folder_url": DRIVE_ONE}
        )).status_code, 404)
        concurrent = await asyncio.gather(*(
            self.client.post(url, headers=self.provider_headers, json={"folder_url": DRIVE_ONE})
            for _ in range(4)
        ))
        self.assertEqual(sorted(result.status_code for result in concurrent), [201, 409, 409, 409])
        created = next(result.json() for result in concurrent if result.status_code == 201)
        self.assertEqual((await self.client.put(
            url, headers=self.other_provider_headers, json={"folder_url": DRIVE_TWO}
        )).status_code, 404)
        self.assertEqual((await self.client.put(
            url, headers=self.provider_headers, json={"folder_url": "https://example.test/drive/folders/a"}
        )).status_code, 422)
        replaced = await self.client.put(url, headers=self.provider_headers, json={"folder_url": DRIVE_TWO})
        self.assertEqual(replaced.status_code, 200, replaced.text)
        self.assertEqual(replaced.json(), {**created, "folder_url": DRIVE_TWO})
        public = await self.client.get(f"/api/marketplace/providers/{self.provider}")
        self.assertEqual(public.status_code, 200, public.text)
        self.assertEqual(public.json()["email"], f"{self.provider}@example.test")
        self.assertEqual(public.json()["phone_no"], "012345")
        service = next(row for row in public.json()["services"] if row["service_id"] == str(self.service))
        self.assertEqual(service["portfolio"], [{
            "id": created["id"], "added_date": created["added_date"], "folder_url": DRIVE_TWO,
        }])
        await self.execute("UPDATE services SET active = FALSE WHERE service_id = :id", id=self.service)
        self.assertEqual((await self.client.get(url)).status_code, 404)
        self.assertEqual((await self.client.put(
            url, headers=self.provider_headers, json={"folder_url": DRIVE_ONE}
        )).status_code, 200)
        self.assertEqual((await self.client.delete(url, headers=self.other_provider_headers)).status_code, 404)
        self.assertEqual((await self.client.delete(url, headers=self.provider_headers)).status_code, 200)

    async def test_all_portfolio_writers_wait_for_the_same_service_lock(self):
        url = f"/api/services/{self.service}/portfolio"
        created = await self.client.post(url, headers=self.provider_headers, json={"folder_url": DRIVE_ONE})
        self.assertEqual(created.status_code, 201, created.text)
        writers = []
        try:
            async with engine.begin() as db:
                await db.execute(
                    text("SELECT service_id FROM services WHERE service_id = :id FOR UPDATE"),
                    {"id": self.service},
                )
                writers = [
                    asyncio.create_task(
                        self.client.request(method, url, headers=self.provider_headers, json=payload)
                    )
                    for method, payload in (
                        ("POST", {"folder_url": DRIVE_ONE}),
                        ("PUT", {"folder_url": DRIVE_TWO}),
                        ("DELETE", None),
                    )
                ]
                async with asyncio.timeout(5):
                    while True:
                        waiting = await self.execute(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE wait_event_type = 'Lock' AND query LIKE '%SELECT active%'"
                        )
                        if waiting.scalar_one() == 3:
                            break
                        await asyncio.sleep(0.01)
        finally:
            results = await asyncio.gather(*writers)
        self.assertEqual(results[2].status_code, 200, results[2].text)
        stored = await self.execute(
            "SELECT count(*) FROM portfolio WHERE service_id = :service_id", service_id=self.service
        )
        self.assertLessEqual(stored.scalar_one(), 1)

    async def test_signup_validates_email_with_declared_dependency(self):
        invalid = await self.client.post(
            "/api/auth/customer/signup",
            json={"email": "not-an-email", "password": "example-password", "name": "Example"},
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["detail"][0]["loc"], ["body", "email"])
