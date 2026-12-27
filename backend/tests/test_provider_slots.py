"""HTTP scheduling tests for a migrated disposable PostgreSQL database."""
import asyncio
import os
import unittest
from datetime import datetime, time, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql+asyncpg://localhost/unused",
    "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "GEOAPIFY_API_KEY": "unused",
    "JWT_SECRET_KEY": "isolated-scheduling-test-signing-only",
}):
    from app.core.dependencies import get_current_user
    from app.database import get_db
    from app.routes import booking_request_routes, booking_routes, scheduling_routes
    from app.services import booking_request_service, booking_service, chat_service, scheduling_service


URL = os.getenv("SETTLEMENT_TEST_DATABASE_URL")
SCHEDULE = "/api/booking-requests/schedule"
BOOKINGS = "/api/bookings"


@unittest.skipUnless(URL, "requires isolated PostgreSQL")
class ProviderSlots(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(URL)
        self.assertEqual(url.database, "kaaj_test")
        self.assertFalse(url.host)
        self.assertTrue(url.query["host"].startswith("/tmp/"))
        self.engine = create_async_engine(url, hide_parameters=True)
        self.addAsyncCleanup(self.engine.dispose)
        self.enterContext(patch.object(booking_request_service, "engine", self.engine))
        self.enterContext(patch.object(booking_request_service, "sync_booking_accepted"))
        self.enterContext(patch.object(booking_request_service, "ensure_conversation_for_booking"))
        self.enterContext(patch.object(booking_service, "sync_booking_rescheduled"))
        accounts = {}
        async with self.engine.begin() as db:
            self.today = await db.scalar(text("SELECT (now() AT TIME ZONE 'Asia/Dhaka')::date"))
            self.day = self.today + timedelta(days=(4 - self.today.weekday()) % 7 or 7)
            for name, role in [("customer", "customer"), ("second", "customer"),
                               ("provider", "provider"), ("other", "provider")]:
                uid = await db.scalar(text(f"""
                    INSERT INTO {role}s(name,email,password_hash)
                    VALUES (:name,:email,'fixture') RETURNING id
                """), {"name": name, "email": uuid4().hex + "@example.org"})
                accounts[name] = dict(role=role, user_id=uid, session_id=uuid4())
            self.provider = accounts["provider"]["user_id"]
            category = await db.scalar(text("INSERT INTO categories(name) VALUES (:name) RETURNING id"),
                                       {"name": uuid4().hex})
            self.ids = []
            for price in [100, 200]:
                service = await db.scalar(text("""
                    INSERT INTO services(service_name,category_id,provider_id,price)
                    VALUES (:name,:category,:provider,:price) RETURNING service_id
                """), dict(name=f"Service {price}", category=category, provider=self.provider, price=price))
                self.ids.append(str(service))

        async def identity(request: Request):
            return accounts[request.headers["account"]]

        async def session():
            async with AsyncSession(self.engine) as db:
                yield db

        app = FastAPI()
        for module in (booking_request_routes, booking_routes, scheduling_routes):
            app.include_router(module.router)
        app.dependency_overrides[get_current_user] = identity
        app.dependency_overrides[get_db] = session
        self.accounts = accounts
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                        headers={"account": "customer"})
        self.addAsyncCleanup(self.client.aclose)

    def change(self, slot, available=False, account="provider", day=None, **extra):
        return self.client.put(SCHEDULE + "/slots", headers={"account": account}, json={
            "appointment_date": str(day or self.day), "slot_number": slot, "is_available": available, **extra,
        })

    async def schedule(self, day=None, account="provider"):
        result = await self.client.get(SCHEDULE, headers={"account": account}, params={"date": str(day or self.day)})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["slots"]

    def availability(self, day):
        return self.client.get(f"/api/providers/{self.provider}/availability", params={"date": str(day)})

    def quote(self, account="customer"):
        return self.client.post(BOOKINGS + "/quote", headers={"account": account}, json=dict(
            service_ids=self.ids, appointment_date=str(self.day), slot_numbers=[1, 3]))

    async def prepare(self, account="customer"):
        quote = await self.quote(account)
        self.assertEqual(quote.status_code, 200, quote.text)
        return dict(appointment_date=str(self.day), slot_numbers=[1, 3], service_address="Test address",
                    quote_token=quote.json()["quote_token"],
                    services=[dict(service_id=s, problem_description="Fixture") for s in self.ids])

    def create(self, body, account="customer"):
        return self.client.post(BOOKINGS, headers={"account": account, "Idempotency-Key": uuid4().hex}, json=body)

    async def test_whole_day_and_independent_idempotent_changes(self):
        for number in [1, 2, 3, 4, 4]:
            self.assertEqual((await self.change(number)).status_code, 204)
        data = (await self.availability(self.day)).json()
        self.assertFalse(data["is_date_available"])
        self.assertTrue(all(s["status"] == "blocked" and not s["is_available"] for s in data["slots"]))
        self.assertTrue(all(s["can_change"] for s in await self.schedule()))
        self.assertTrue(all(s["status"] == "free" for s in await self.schedule(account="other")))
        self.assertTrue(all(s["status"] == "free" for s in await self.schedule(self.day + timedelta(days=1))))
        for _ in range(2):
            self.assertEqual((await self.change(3, True)).status_code, 204)
        self.assertEqual([s["status"] for s in await self.schedule()], ["blocked", "blocked", "free", "blocked"])

    async def test_access_time_and_window(self):
        day = self.today + timedelta(days=31)
        self.assertEqual((await self.change(1, account="customer")).status_code, 403)
        self.assertEqual((await self.change(1, account="other", provider_id=str(self.provider))).status_code, 422)
        for args in [(5,), (True,), (1, "false")]:
            self.assertEqual((await self.change(*args)).status_code, 422)
        self.assertEqual((await self.change(1, day="bad")).status_code, 422)
        self.assertEqual((await self.change(1, day=day)).status_code, 204)
        self.assertEqual((await self.availability(day)).status_code, 422)
        start = datetime.combine(self.today, time(9))
        with patch.object(scheduling_service, "clock", return_value=(None, start)):
            for available in (True, False):
                self.assertEqual((await self.change(1, available, day=self.today)).status_code, 409)
            slots = await self.schedule(self.today)
            self.assertTrue(slots[0]["is_elapsed"])
            self.assertFalse(slots[0]["can_change"])
            self.assertTrue(slots[1]["can_change"])

    async def test_friday_booking_and_reschedule(self):
        body = await self.prepare()
        self.assertEqual((await self.change(3)).status_code, 204)
        for response in (await self.quote(), await self.create(body)):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["detail"]["unavailable_slots"], [3])
        self.assertEqual((await self.change(3, True)).status_code, 204)
        result = await self.create(body)
        self.assertEqual(result.status_code, 200, result.text)
        booking = result.json()
        self.assertEqual([booking[k] for k in ("subtotal", "platform_fee", "tax_amount", "final_total")],
                         [600, 15, 60, 675])
        bid = booking["booking_id"]
        self.assertEqual((await self.schedule())[0]["status"], "pending")
        self.assertEqual((await self.change(1)).status_code, 409)
        accepted = await self.client.patch(f"/api/booking-requests/{bid}/accept", headers={"account": "provider"})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual((await self.schedule())[0]["status"], "occupied")
        self.assertEqual((await self.change(1)).status_code, 409)
        target = self.day + timedelta(days=7)
        move = dict(appointment_date=str(target), slot_numbers=[2, 4])
        self.assertEqual((await self.change(4, day=target)).status_code, 204)
        self.assertEqual((await self.client.patch(f"{BOOKINGS}/{bid}", json=move)).status_code, 409)
        self.assertEqual((await self.schedule())[0]["booking_id"], bid)
        self.assertEqual((await self.change(4, True, day=target)).status_code, 204)
        result = await self.client.patch(f"{BOOKINGS}/{bid}", json=move)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual((await self.schedule(target))[3]["booking_id"], bid)
        self.assertTrue(all(s["status"] == "free" for s in await self.schedule()))

    async def test_accepted_booking_chat_access_and_preview(self):
        bid = (await self.create(await self.prepare())).json()["booking_id"]
        accepted = await self.client.patch(f"/api/booking-requests/{bid}/accept", headers={"account": "provider"})
        self.assertEqual(accepted.status_code, 200)
        async with AsyncSession(self.engine) as db:
            customer = self.accounts["customer"]
            room = await chat_service.get_or_create_conversation_for_booking(bid, customer, db)
            room_id = room["conversation_id"]
            await chat_service.send_text_message(room_id, customer, "  Hello  ", db)
            listing = await chat_service.list_user_conversations(self.accounts["provider"], db)
            self.assertEqual(listing["conversations"][0]["last_message_preview"], "Hello")
            with self.assertRaises(HTTPException) as denied:
                await chat_service.send_text_message(room_id, self.accounts["other"], "Denied", db)
            self.assertEqual(denied.exception.status_code, 403)

    async def test_acceptance_rechecks_even_an_out_of_band_block(self):
        bid = (await self.create(await self.prepare())).json()["booking_id"]
        # Simulate an inconsistent external write that the provider API itself forbids.
        async with self.engine.begin() as db:
            await db.execute(text("""
                INSERT INTO provider_slot_blocks(provider_id, appointment_date, slot_number)
                VALUES (:provider, :day, 3)
            """), dict(provider=self.provider, day=self.day))
        result = await self.client.patch(f"/api/booking-requests/{bid}/accept", headers={"account": "provider"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["detail"]["unavailable_slots"], [3])
        booking_request_service.sync_booking_accepted.assert_not_awaited()

    async def run_concurrently(self, first, second):
        # Align both independent transactions immediately before the real provider row lock.
        barrier = asyncio.Barrier(2)
        lock = scheduling_service.lock_provider

        async def synchronized(db, provider):
            await barrier.wait()
            await lock(db, provider)

        with (patch.object(scheduling_service, "lock_provider", synchronized),
              patch.object(booking_service, "lock_provider", synchronized)):
            return await asyncio.wait_for(asyncio.gather(first, second), timeout=10)

    async def test_two_customers_compete_for_the_same_visit(self):
        first = await self.prepare()
        second = await self.prepare("second")
        results = await self.run_concurrently(self.create(first), self.create(second, "second"))
        winner, conflict = sorted(results, key=lambda response: response.status_code)
        self.assertEqual((winner.status_code, conflict.status_code), (200, 409))
        self.assertEqual(conflict.json()["detail"]["unavailable_slots"], [1, 3])
        schedule = await self.schedule()
        for index in (0, 2):
            self.assertEqual(schedule[index]["booking_id"], winner.json()["booking_id"])

    async def race(self, operation, slot):
        booking, block = await self.run_concurrently(operation, self.change(slot))
        self.assertIn((booking.status_code, block.status_code), [(200, 409), (409, 204)])
        async with self.engine.connect() as db:
            counts = (await db.execute(text("""
                SELECT (SELECT count(*) FROM bookings WHERE provider_id=:id AND appointment_date=:day
                        AND :slot=ANY(slot_numbers)),
                       (SELECT count(*) FROM provider_slot_blocks WHERE provider_id=:id AND appointment_date=:day
                        AND slot_number=:slot)
            """), dict(id=self.provider, day=self.day, slot=slot))).one()
        self.assertEqual(tuple(counts), (1, 0) if booking.is_success else (0, 1))
        return booking.is_success

    async def test_create_race(self):
        won = await self.race(self.create(await self.prepare()), 3)
        self.assertEqual((await self.schedule())[0]["status"], "pending" if won else "free")

    async def test_reschedule_race(self):
        bid = (await self.create(await self.prepare())).json()["booking_id"]
        won = await self.race(self.client.patch(f"{BOOKINGS}/{bid}", json={"slot_numbers": [2, 4]}), 4)
        self.assertEqual((await self.schedule())[0]["status"], "free" if won else "pending")
