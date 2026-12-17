import asyncio
import json
import os
import unittest
from contextlib import ExitStack, asynccontextmanager
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.websockets import WebSocketDisconnect

# Configure the imported application without using any real credentials or network services.
with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql+asyncpg://feature32:unused@localhost/unused",
    "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "GEOAPIFY_API_KEY": "unused",
    "JWT_SECRET_KEY": "feature-32-in-memory-test-key-only",
    "JWT_ALGORITHM": "HS256",
    "FRONTEND_URL": "http://testserver",
}):
    from app.core.booking_lifecycle import BookingStatus, transition_error
    from app.core.security import create_access_token
    from app.database import get_db
    from app.routes.booking_request_routes import router
    from app.schemas.booking_request_schema import BookingAccount
    from app.schemas.booking_schema import CreateBookingRequest, UpdateBookingRequest
    from app.services import booking_progress_stream as stream
    from app.services import booking_request_service as service
    from app.services import booking_service as booking_writer
    from app.services import calendar_sync_service as calendar
    from app.services import scheduling_service as scheduling


ORIGIN = "http://testserver"
BASE = "/api/booking-requests"
APPOINTMENT = datetime(2030, 1, 7, 3, tzinfo=timezone.utc)


class Result:
    def __init__(self, *rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)

    def one_or_none(self):
        return self.rows[0] if self.rows else None

    def first(self):
        return self.one_or_none()

    def one(self):
        return self.rows[0]

    def scalar_one_or_none(self):
        return self.one_or_none()

    def scalars(self):
        return self


class Store:
    """Model a committed booking and a serialized writer without executing SQL."""

    def __init__(self, status="pending"):
        self.booking = {
            "booking_id": uuid4(), "customer_id": uuid4(), "provider_id": uuid4(), "status": status,
            "appointment_date": APPOINTMENT.date(), "appointment_at": APPOINTMENT, "slot_numbers": [1, 2],
        }
        self.history = []
        self.schedule = []
        self.execution = None
        self.clock = APPOINTMENT - timedelta(hours=4)
        self.fail_history = False
        self.lock = asyncio.Lock()
        self.sessions = {}
        self.snapshot_read = Event()

    @property
    def booking_id(self):
        return self.booking["booking_id"]

    def account(self, role, own=True):
        return BookingAccount(account_type=role, account_id=self.booking[f"{role}_id"] if own else uuid4())

    def token(self, account):
        sid = uuid4()
        self.sessions[sid] = account.account_id
        return create_access_token(str(account.account_id), account.account_type, str(sid)), sid

    def headers(self, account):
        return {"Authorization": f"Bearer {self.token(account)[0]}"}

    @asynccontextmanager
    async def transaction(self, *, write=False):
        if write:
            async with self.lock:
                transaction = Connection(self)
                yield transaction
                self.booking = transaction.booking
                self.history = transaction.history
                self.execution = transaction.execution
        else:
            yield Connection(self)

    @asynccontextmanager
    async def session(self):
        db = AsyncMock()

        async def query(statement, params):
            sql = str(statement)
            assert "FROM sessions" in sql and "expires_at > :now" in sql
            sid = params["session_id"]
            return Result(sid) if self.sessions.get(sid) == params["user_id"] else Result()

        db.execute.side_effect = query
        yield db

    async def http_dependency(self):
        async with self.session() as db:
            yield db


class Connection:
    def __init__(self, store):
        self.store = store
        self.booking = deepcopy(store.booking)
        self.history = deepcopy(store.history)
        self.execution = deepcopy(store.execution)

    async def scalar(self, statement, params):
        sql = str(statement)
        if "SELECT id FROM providers" in sql:
            return self.booking["provider_id"]
        if "UPDATE service_execution_records" in sql:
            if self.execution is not None and self.execution["completed_at"] is None:
                self.execution["completed_at"] = params["instant"]
                return params["id"]
            return None
        raise AssertionError(sql)

    async def execute(self, statement, params=None):
        sql = str(statement)
        if "clock_timestamp() AS instant" in sql:
            return Result((self.store.clock, self.store.clock.replace(tzinfo=None) + timedelta(hours=6)))
        if "SELECT customer_id, provider_id FROM bookings" in sql or "FROM bookings AS b WHERE b.booking_id = :booking_id FOR UPDATE" in sql:
            return Result(self.booking) if params["booking_id"] == self.store.booking_id else Result()
        if "SELECT DISTINCT selected.slot" in sql:
            return Result()
        if "INSERT INTO service_execution_records" in sql:
            assert self.execution is None
            self.execution = {"started_at": params["instant"], "completed_at": None}
            return Result()
        if "UPDATE bookings SET status" in sql:
            self.booking["status"] = params["status"]
            return Result()
        if "INSERT INTO booking_status_history" in sql:
            assert "previous_status, actor_id" in sql
            if self.store.fail_history:
                raise HTTPException(500, "Simulated history write failure")
            self.history.append({**params, "history_id": str(uuid4())})
            return Result()
        if "FROM service_activities" in sql:
            return self.progress(sql, params)
        if "h.changed_by_customer IS FALSE" in sql:
            if params["account_id"] != self.booking["customer_id"]:
                return Result()
            notices = [
                {"id": f"status:{entry['history_id']}", "booking_id": entry["id"],
                 "status": entry["status"], "changed_at": entry["changed_at"]}
                for entry in reversed(self.history) if not entry["customer"]
            ]
            return Result(*notices[:params["limit"]])
        if "COUNT(*) FILTER" in sql:
            assert params["id"] == self.booking["provider_id"]
            statuses = ("pending", "accepted", "on_the_way", "in_progress", "completed", "declined", "cancelled")
            assert all(f"status = '{status}'" in sql for status in statuses)
            return Result({"total": 1, **{status: int(self.booking["status"] == status) for status in statuses}})
        raise AssertionError(sql)

    def progress(self, sql, params):
        assert "ORDER BY a.occurred_at, a.activity_group, a.activity_order" in sql
        assert "statement_timestamp() AS eligibility_at" in sql
        assert "jsonb_array_length(b.schedule_history) AS schedule_revision" in sql
        assert "LEFT JOIN service_execution_records" in sql
        assert "b.customer_id = :account_id" in sql and "b.provider_id = :account_id" in sql
        self.store.snapshot_read.set()
        if params["id"] != self.store.booking_id or self.booking.get(f"{params['role']}_id") != params["account_id"]:
            return Result()
        status_activities = [
            {"activity_id": f"status:{entry['history_id']}", "activity_type": "status_changed",
             "occurred_at": entry["changed_at"], "actor_role": "customer" if entry["customer"] else "provider",
             "actor_id": entry["actor_id"], "previous_status": entry["previous_status"],
             "new_status": entry["status"], "reason": entry["reason"]}
            for entry in self.history
        ]
        activities = [
            (entry["occurred_at"], group, index, entry)
            for group, entries in enumerate((self.store.schedule, status_activities))
            for index, entry in enumerate(entries)
        ]
        current = {key: self.booking[key] for key in ("booking_id", "status", "appointment_at", "appointment_date", "slot_numbers")}
        execution = self.execution or {"started_at": None, "completed_at": None}
        return Result({**current, **execution, "eligibility_at": self.store.clock,
                       "schedule_revision": len(self.store.schedule), "activities": [entry for *_, entry in sorted(activities)]})


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store()
        self.provider = self.store.account("provider")
        self.customer = self.store.account("customer")
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.object(AsyncEngine, "connect", side_effect=AssertionError("Database access forbidden")))
        self.patches.enter_context(patch.object(service, "booking_transaction", self.store.transaction))
        self.calendar_sync = self.patches.enter_context(patch.object(service, "sync_booking_accepted", new_callable=AsyncMock))
        self.calendar_delete = self.patches.enter_context(patch.object(service, "remove_booking_from_calendars", new_callable=AsyncMock))

    async def test_creation_records_customer_once(self):
        service_id = uuid4()
        request = CreateBookingRequest(
            appointment_date=APPOINTMENT.date(), slot_numbers=[1, 2], service_address="Appointment address",
            services=[{"service_id": service_id, "problem_description": "Service details"}], quote_token="quote",
        )
        db = AsyncMock()
        db.execute.side_effect = [Result((self.store.booking_id, APPOINTMENT)), Result(), Result()]
        user = {"role": "customer", "user_id": self.customer.account_id, "session_id": uuid4()}
        price = Decimal("100.00")
        amounts = {"platform_fee": Decimal("5.00"), "tax_amount": Decimal("20.00")}
        provider_id = self.provider.account_id
        local_now = self.store.clock.replace(tzinfo=None) + timedelta(hours=6)

        @asynccontextmanager
        async def transaction(_db):
            yield

        with (
            patch.object(booking_writer, "write_transaction", transaction),
            patch.object(booking_writer, "reserve_idempotency_key", AsyncMock(return_value=None)) as reserve_key,
            patch.object(booking_writer, "verify_quote", return_value=(provider_id, {service_id: price}, amounts)),
            patch.object(booking_writer, "lock_provider", AsyncMock()),
            patch.object(booking_writer, "available_services", AsyncMock(return_value=[{
                "service_id": service_id, "provider_id": provider_id, "price": price, "service_name": "Test service",
            }])),
            patch.object(booking_writer, "clock", AsyncMock(return_value=(self.store.clock, local_now))),
            patch.object(booking_writer, "require_free_slots", AsyncMock()),
            patch.object(booking_writer, "record_status", AsyncMock()) as record_status,
        ):
            first = await booking_writer.create_booking(request, "same-key", db, user)
            reserve_key.return_value = first
            retry = await booking_writer.create_booking(request, "same-key", db, user)

        self.assertEqual(first, retry)
        self.assertEqual(first["status"], "pending")
        record_status.assert_awaited_once_with(
            db, self.store.booking_id, "pending", "customer", changed_at=self.store.clock, actor_id=self.customer.account_id,
        )

    async def test_reschedule_records_customer_and_previous_status(self):
        booking = {**self.store.booking, "status": "accepted", "slot_count": 2,
                   "platform_fee": 0, "tax_amount": 0}
        day = booking["appointment_date"] + timedelta(days=1)
        request = UpdateBookingRequest(appointment_date=day, slot_numbers=[3, 4])
        local_now = self.store.clock.replace(tzinfo=None) + timedelta(hours=6)
        db = AsyncMock()
        db.scalar.return_value = Decimal("100.00")
        db.execute.side_effect = [Result(), Result({**booking, "status": "pending", "base_subtotal": db.scalar.return_value})]
        calendar_sync = AsyncMock()

        @asynccontextmanager
        async def transaction(_db):
            yield
            calendar_sync.assert_not_awaited()

        with (
            patch.object(booking_writer, "write_transaction", transaction),
            patch.object(booking_writer, "lock_booking", AsyncMock(return_value=booking)),
            patch.object(booking_writer, "clock", AsyncMock(return_value=(self.store.clock, local_now))),
            patch.object(booking_writer, "require_free_slots", AsyncMock()) as free_slots,
            patch.object(booking_writer, "record_status", AsyncMock()) as record_status,
            patch.object(booking_writer, "sync_booking_rescheduled", calendar_sync),
        ):
            await booking_writer.update_booking(self.store.booking_id, request, db, {
                "role": "customer", "user_id": self.customer.account_id,
            })

        schedule = json.loads(db.execute.await_args_list[0].args[1]["history"])[0]
        self.assertEqual(schedule["changed_by"], "customer")
        self.assertEqual(schedule["previous_appointment_date"], booking["appointment_date"].isoformat())
        self.assertEqual(schedule["new_appointment_date"], day.isoformat())
        self.assertEqual(schedule["previous_slot_numbers"], [1, 2])
        self.assertEqual(schedule["new_slot_numbers"], [3, 4])
        free_slots.assert_awaited_once_with(db, booking["provider_id"], day, [3, 4], exclude_booking_id=self.store.booking_id)
        record_status.assert_awaited_once_with(
            db, self.store.booking_id, "pending", "customer", reason="Booking rescheduled for provider approval.",
            changed_at=self.store.clock, previous_status="accepted", actor_id=self.customer.account_id,
        )
        calendar_sync.assert_awaited_once_with(self.store.booking_id)

    def test_allowed_and_terminal_transitions(self):
        expected = {
            "pending": {"accepted", "declined", "cancelled"},
            "accepted": {"on_the_way", "cancelled", "pending"},  # Pending is the existing reschedule path.
            "on_the_way": {"in_progress"}, "in_progress": {"completed"},
        }
        for current in BookingStatus.__args__:
            for target in BookingStatus.__args__:
                with self.subTest(current=current, target=target):
                    self.assertEqual(transition_error(current, target, appointment_start=APPOINTMENT,
                                     now=APPOINTMENT, payment_verified=True) is None, target in expected.get(current, set()))

    async def test_accept_on_way_start_complete_and_duration(self):
        booking_id = self.store.booking_id
        await service.accept_booking(booking_id, self.provider)
        self.calendar_sync.assert_awaited_once_with(booking_id)
        await service.update_service_progress(booking_id, self.provider, "on_the_way")
        self.assertIsNone(self.store.execution)
        self.store.clock = APPOINTMENT
        with patch.object(service, "verify_service_payment", new=AsyncMock(return_value=True)) as verify:
            await service.update_service_progress(booking_id, self.provider, "in_progress")
            verify.assert_awaited_once_with(booking_id)
        self.store.clock += timedelta(minutes=27, seconds=3)
        await service.update_service_progress(booking_id, self.provider, "completed")
        for account in (self.customer, self.provider):
            progress = await service.get_booking_progress(booking_id, account)
            self.assertEqual(progress["duration_seconds"], 1623)
            self.assertEqual(progress["started_at"], APPOINTMENT)
            self.assertEqual(progress["completed_at"], self.store.clock)
            self.assertEqual(progress["slot_numbers"], [1, 2])
        self.assertEqual([row["status"] for row in self.store.history], ["accepted", "on_the_way", "in_progress", "completed"])
        self.assertEqual([row["previous_status"] for row in self.store.history], ["pending", "accepted", "on_the_way", "in_progress"])
        self.assertTrue(all(row["actor_id"] == self.provider.account_id and row["changed_at"] for row in self.store.history))
        self.calendar_delete.assert_not_awaited()

    async def test_decline_cancel_and_terminal_status(self):
        booking_id = self.store.booking_id
        await service.decline_booking(booking_id, self.provider, "Unavailable")
        self.assertEqual(self.store.history[-1]["reason"], "Unavailable")
        with self.assertRaises(HTTPException):
            await service.accept_booking(booking_id, self.provider)
        for current in ("pending", "accepted"):
            self.store.booking["status"] = current
            await service.cancel_booking(booking_id, self.customer, "Change of plans")
            self.assertEqual(self.store.history[-1]["previous_status"], current)
            self.assertTrue(self.store.history[-1]["customer"])
        self.assertEqual(self.calendar_delete.await_count, 2)
        self.assertIsNone(self.store.execution)

    async def test_start_time_and_payment_fail_closed(self):
        self.store.booking["status"] = "on_the_way"
        booking_id = self.store.booking_id
        with patch.object(service, "verify_service_payment", new=AsyncMock(return_value=True)) as verify:
            with self.assertRaisesRegex(HTTPException, "scheduled appointment time"):
                await service.update_service_progress(booking_id, self.provider, "in_progress")
            verify.assert_not_awaited()
        self.store.clock = APPOINTMENT
        with self.assertRaisesRegex(HTTPException, "currently unavailable"):
            await service.update_service_progress(booking_id, self.provider, "in_progress")
        with patch.object(service, "verify_service_payment", new=AsyncMock(return_value=False)):
            with self.assertRaisesRegex(HTTPException, "Successful payment is required"):
                await service.update_service_progress(booking_id, self.provider, "in_progress")
        self.assertEqual(self.store.history, [])
        self.assertIsNone(self.store.execution)

    async def test_provider_eligibility_uses_the_snapshot_database_time(self):
        self.store.booking["status"] = "on_the_way"
        with patch.object(service, "verify_service_payment", new=AsyncMock(return_value=True)) as verify:
            before = await service.get_booking_progress(self.store.booking_id, self.provider)
            self.assertIsNone(before["provider_progress"]["next_status"])
            verify.assert_not_awaited()
            self.store.clock = APPOINTMENT
            at_start = await service.get_booking_progress(self.store.booking_id, self.provider)
            self.assertEqual(at_start["provider_progress"]["next_status"], "in_progress")
            verify.assert_awaited_once_with(self.store.booking_id)

    async def test_bad_transition_and_unrelated_accounts(self):
        self.store.booking["status"] = "accepted"
        for account, target, status in (
            (self.provider, "completed", 409), (self.customer, "on_the_way", 403),
            (self.store.account("provider", own=False), "on_the_way", 403),
        ):
            with self.assertRaises(HTTPException) as exc:
                await service.update_service_progress(self.store.booking_id, account, target)
            self.assertEqual(exc.exception.status_code, status)
        for role in ("provider", "customer"):
            with self.assertRaises(HTTPException) as exc:
                await service.get_booking_progress(self.store.booking_id, self.store.account(role, own=False))
            self.assertEqual(exc.exception.status_code, 404)
        self.assertEqual(self.store.history, [])

    async def test_rollback_and_duplicate_progress_requests(self):
        self.store.booking["status"] = "on_the_way"
        self.store.clock = APPOINTMENT
        self.store.fail_history = True
        with patch.object(service, "verify_service_payment", new=AsyncMock(return_value=True)):
            with self.assertRaisesRegex(HTTPException, "Simulated history write failure"):
                await service.update_service_progress(self.store.booking_id, self.provider, "in_progress")
            self.assertEqual(self.store.booking["status"], "on_the_way")
            self.assertIsNone(self.store.execution)
            self.assertEqual(self.store.history, [])
            self.store.fail_history = False
            outcomes = await asyncio.gather(*(
                service.update_service_progress(self.store.booking_id, self.provider, "in_progress") for _ in range(2)
            ), return_exceptions=True)
        self.assertEqual([result.status_code for result in outcomes if isinstance(result, HTTPException)], [409])
        self.assertEqual(len(self.store.history), 1)

    async def test_activity_order_and_notification_scope(self):
        self.store.schedule.append({
            "activity_id": "schedule:1", "activity_type": "schedule_changed", "actor_role": "customer",
            "actor_id": self.customer.account_id, "occurred_at": self.store.clock - timedelta(hours=1),
            "schedule_change": {"previous_appointment_date": date(2030, 1, 6), "previous_slot_numbers": [1],
                                "new_appointment_date": APPOINTMENT.date(), "new_slot_numbers": [1, 2],
                                "changed_by": "customer", "changed_at": self.store.clock - timedelta(hours=1)},
        })
        await service.accept_booking(self.store.booking_id, self.provider)
        self.store.clock += timedelta(seconds=1)
        await service.cancel_booking(self.store.booking_id, self.customer, "Change of plans")
        snapshot = await service.get_booking_progress(self.store.booking_id, self.customer)
        self.assertEqual([a["activity_type"] for a in snapshot["activities"]],
                         ["schedule_changed", "status_changed", "status_changed"])
        notices = await service.get_customer_booking_notifications(self.customer)
        self.assertEqual([n["id"] for n in notices["notifications"]], [snapshot["activities"][1]["activity_id"]])
        unrelated = self.store.account("customer", own=False)
        self.assertEqual(await service.get_customer_booking_notifications(unrelated), {"notifications": []})
        with self.assertRaises(HTTPException) as exc:
            await service.get_customer_booking_notifications(self.provider)
        self.assertEqual(exc.exception.status_code, 403)

    async def test_equal_time_schedule_entries_keep_numeric_order_before_status(self):
        for position in range(1, 13):
            self.store.schedule.append({
                "activity_id": f"schedule:{position}", "activity_type": "schedule_changed",
                "occurred_at": self.store.clock,
            })
        await service.accept_booking(self.store.booking_id, self.provider)
        snapshot = await service.get_booking_progress(self.store.booking_id, self.customer)
        self.assertEqual(snapshot["schedule_revision"], 12)
        self.assertEqual([activity["activity_id"] for activity in snapshot["activities"][:-1]],
                         [f"schedule:{position}" for position in range(1, 13)])
        self.assertEqual(snapshot["activities"][-1]["new_status"], "accepted")

    async def test_completed_reservation_and_calendar_appointment(self):
        self.assertIn("'completed'", scheduling.SLOT_RESERVING_STATUS_SQL)
        self.assertNotIn("'cancelled'", scheduling.SLOT_RESERVING_STATUS_SQL)
        completed = {**self.store.booking, "status": "completed"}
        slots = dict((slot["slot_number"], slot["status"]) for slot, _ in scheduling.daily_slots(
            APPOINTMENT.date(), {1: completed, 2: completed},
        ))
        self.assertEqual(slots, {1: "occupied", 2: "occupied", 3: "free", 4: "free"})
        self.assertIsNotNone(scheduling.cancellation_restriction("completed", timedelta(days=1)))
        with self.assertRaises(HTTPException):
            scheduling.require_reschedulable(completed, self.store.clock)
        event_booking = {**completed, "subtotal": 0, "platform_fee": 0, "tax_amount": 0,
                         "provider_name": "Provider", "customer_name": "Customer", "service_address": "Test address",
                         "started_at": APPOINTMENT, "completed_at": APPOINTMENT + timedelta(minutes=10)}
        payload = calendar._build_google_event_payload(event_booking, "customer")
        self.assertEqual(payload["start"]["dateTime"], "2030-01-07T09:00:00+06:00")
        self.assertEqual(payload["end"]["dateTime"], "2030-01-07T14:00:00+06:00")
        with patch.object(calendar, "AsyncSessionLocal", self.store.session), \
             patch.object(calendar, "_calendar_booking_transaction", fake_transaction), \
             patch.object(calendar, "_load_booking_event_details", new=AsyncMock(return_value=event_booking)), \
             patch.object(calendar, "_upsert_google_event_for_account", new_callable=AsyncMock) as sync:
            await calendar.sync_booking_accepted(self.store.booking_id)
            self.assertEqual(sync.await_count, 2)


@asynccontextmanager
async def fake_transaction(*_args):
    yield


class CalendarSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store("on_the_way")
        self.booking = self.store.booking
        self.db = AsyncMock()
        self.db.begin = fake_transaction
        self.provider_id = self.booking["provider_id"]
        patcher = patch.object(AsyncEngine, "connect", side_effect=AssertionError("Database access forbidden"))
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_manual_sync_allows_confirmed_lifecycle_only(self):
        with (
            patch.object(calendar, "_calendar_booking_transaction", fake_transaction),
            patch.object(calendar, "_load_booking_event_details", AsyncMock(return_value=self.booking)),
            patch.object(calendar, "get_calendar_status", AsyncMock(return_value={"connected": True})),
            patch.object(calendar, "_upsert_google_event_for_account", AsyncMock(return_value="test-event")) as sync,
        ):
            for status in ("accepted", "on_the_way", "in_progress", "completed"):
                self.booking["status"] = status
                result = await calendar.sync_single_booking_for_user(self.store.booking_id, "provider", self.provider_id, self.db)
                self.assertTrue(result["synced"])
            for status in ("pending", "cancelled", "declined"):
                self.booking["status"] = status
                with self.assertRaises(HTTPException) as exc:
                    await calendar.sync_single_booking_for_user(self.store.booking_id, "provider", self.provider_id, self.db)
                self.assertEqual(exc.exception.status_code, 409)
            self.assertEqual(sync.await_count, 4)

    async def test_bulk_rechecks_status_after_selection_and_retries_cancellation(self):
        cancelled = {**self.booking, "booking_id": uuid4(), "status": "cancelled"}
        advanced = {**self.booking, "status": "in_progress"}
        self.db.execute.return_value = Result(advanced["booking_id"], cancelled["booking_id"])
        with (
            patch.object(calendar, "_calendar_booking_transaction", fake_transaction),
            patch.object(calendar, "get_calendar_status", AsyncMock(return_value={"connected": True})),
            patch.object(calendar, "_load_booking_event_details", AsyncMock(side_effect=[advanced, cancelled])),
            patch.object(calendar, "_upsert_google_event_for_account", AsyncMock(return_value="test-event")) as sync,
            patch.object(calendar, "_remove_google_event", AsyncMock(return_value=False)) as remove,
        ):
            result = await calendar.sync_all_for_user("provider", self.provider_id, self.db)
        self.assertIn("'on_the_way', 'in_progress', 'completed'", str(self.db.execute.await_args.args[0]))
        self.assertEqual(result["synced_count"], 1)
        self.assertIn("Sync again to retry", result["message"])
        sync.assert_awaited_once()
        remove.assert_awaited_once()

    async def test_cancellation_waits_for_in_flight_acceptance_sync(self):
        self.booking["status"] = "accepted"
        lock = asyncio.Lock()
        syncing = asyncio.Event()
        finish = asyncio.Event()
        events = set()

        @asynccontextmanager
        async def serialized(_db, _booking_id):
            async with lock:
                yield

        async def upsert(_booking, role, *_args):
            syncing.set()
            await finish.wait()
            events.add(role)

        async def remove(_booking_id, role, *_args, **_kwargs):
            events.remove(role)
            return True

        with (
            patch.object(calendar, "AsyncSessionLocal", self.store.session),
            patch.object(calendar, "_calendar_booking_transaction", serialized),
            patch.object(calendar, "_load_booking_event_details", AsyncMock(side_effect=lambda *_: self.booking.copy())),
            patch.object(calendar, "_upsert_google_event_for_account", upsert),
            patch.object(calendar, "_remove_google_event", remove),
        ):
            acceptance = asyncio.create_task(calendar.sync_booking_accepted(self.store.booking_id))
            await asyncio.wait_for(syncing.wait(), 1)
            self.booking["status"] = "cancelled"
            cancellation = asyncio.create_task(calendar.remove_booking_from_calendars(self.store.booking_id))
            await asyncio.sleep(0)
            self.assertFalse(cancellation.done())
            finish.set()
            await asyncio.wait_for(asyncio.gather(acceptance, cancellation), 1)
        self.assertEqual(events, set())

    async def test_failed_google_deletion_preserves_mapping_until_success(self):
        client = AsyncMock()
        self.db.execute.return_value = Result({"google_event_id": "old-event", "calendar_id": "primary", "sync_status": "synced"})
        with patch.object(calendar, "_ensure_valid_access_token", AsyncMock(return_value="mock-token")):
            client.delete.return_value = httpx.Response(503)
            self.assertFalse(await calendar._remove_google_event(self.store.booking_id, "provider", self.provider_id, self.db, client))
            self.assertEqual(self.db.execute.await_args.args[1]["sync_status"], "delete_pending")
            self.assertEqual(self.db.execute.await_args.args[1]["event_id"], "old-event")
            client.delete.return_value = httpx.Response(404)
            self.assertTrue(await calendar._remove_google_event(self.store.booking_id, "provider", self.provider_id, self.db, client))
            self.assertIn("DELETE FROM calendar_events", str(self.db.execute.await_args.args[0]))

    async def test_timed_out_insert_can_be_reconciled_using_its_stable_id(self):
        client = AsyncMock()
        client.post.side_effect = httpx.ReadTimeout("simulated timeout")
        connection = {"calendar_id": "primary"}
        self.db.execute.side_effect = [Result(connection), Result(), Result()]
        booking = {**self.booking, "subtotal": 0, "platform_fee": 0, "tax_amount": 0,
                   "customer_name": "Customer", "provider_name": "Provider", "service_address": "Address"}
        with patch.object(calendar, "_ensure_valid_access_token", AsyncMock(return_value="mock-token")):
            result = await calendar._upsert_google_event_for_account(booking, "provider", self.provider_id, self.db, client)
        self.assertIsNone(result)
        self.assertEqual(self.db.execute.await_args.args[1]["sync_status"], "sync_pending")
        event_id = client.post.await_args.kwargs["json"]["id"]
        self.assertEqual(self.db.execute.await_args.args[1]["event_id"], event_id)
        self.assertNotEqual(calendar._google_event_id(self.store.booking_id, "customer"), event_id)

        self.db.execute.side_effect = [
            Result({**connection, "google_event_id": event_id, "sync_status": "sync_pending"}), Result(),
        ]
        client.delete.return_value = httpx.Response(404)
        with patch.object(calendar, "_ensure_valid_access_token", AsyncMock(return_value="mock-token")):
            result = await calendar._remove_google_event(self.store.booking_id, "provider", self.provider_id, self.db, client)
        self.assertFalse(result)
        self.assertEqual(self.db.execute.await_args.args[1]["sync_status"], "delete_pending")


class ProgressAPITests(unittest.TestCase):
    def setUp(self):
        self.store = Store("accepted")
        self.customer = self.store.account("customer")
        self.provider = self.store.account("provider")
        self.path = f"{BASE}/{self.store.booking_id}/progress"
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(AsyncEngine, "connect", side_effect=AssertionError("Database access forbidden")))
        stack.enter_context(patch.object(service, "booking_transaction", self.store.transaction))
        stack.enter_context(patch.object(stream, "AsyncSessionLocal", self.store.session))
        stack.enter_context(patch.object(stream, "POLL_INTERVAL_SECONDS", 0.03))
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = self.store.http_dependency
        self.client = stack.enter_context(TestClient(app))

    def connect(self, token, origin=ORIGIN):
        return self.client.websocket_connect(f"{self.path}/stream", headers={"Origin": origin})

    def test_http_auth_and_registered_endpoints(self):
        for account in (self.customer, self.provider):
            self.assertEqual(self.client.get(self.path, headers=self.store.headers(account)).status_code, 200)
        self.assertEqual(self.client.get(self.path, headers=self.store.headers(self.store.account("customer", own=False))).status_code, 404)
        self.assertEqual(self.client.patch(self.path, headers=self.store.headers(self.customer), json={"status": "on_the_way"}).status_code, 403)
        self.assertEqual(self.client.patch(self.path, headers=self.store.headers(self.provider), json={"status": "on_the_way", "isPaid": True}).status_code, 422)
        token, sid = self.store.token(self.provider)
        del self.store.sessions[sid]
        self.assertEqual(self.client.get(self.path, headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        self.assertEqual(self.client.get(f"{BASE}/notifications", headers=self.store.headers(self.provider)).status_code, 403)
        self.assertEqual(self.client.get(f"{BASE}/notifications?limit=0", headers=self.store.headers(self.customer)).status_code, 422)
        self.assertIn(f"{BASE}/active", self.client.get("/openapi.json").json()["paths"])

    def test_active_bookings_use_provider_scope_and_pagination(self):
        item = {**self.store.booking, "customer_name": "Customer", "service_address": "Test address",
                "service_count": 1, "subtotal": "100.00", "platform_fee": "0.00", "tax_amount": "0.00",
                "final_total": "100.00", "created_at": APPOINTMENT, "slot_count": 2, "eligibility_at": self.store.clock}
        page = {"bookings": [item], "page": 2, "limit": 1, "total": 2, "total_pages": 2}
        with patch.object(service, "booking_page", new=AsyncMock(return_value=page)) as read:
            response = self.client.get(f"{BASE}/active?page=2&limit=1", headers=self.store.headers(self.provider))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["bookings"][0]["provider_progress"]["next_status"], "on_the_way")
            read.assert_awaited_once_with(self.provider, None, 2, 1, active_only=True)
        self.assertEqual(self.client.get(f"{BASE}/active", headers=self.store.headers(self.customer)).status_code, 403)

    def test_summary_counts_lifecycle_statuses(self):
        for status in ("on_the_way", "in_progress", "completed"):
            self.store.booking["status"] = status
            response = self.client.get(f"{BASE}/summary", headers=self.store.headers(self.provider))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()[status], 1)
            self.assertEqual(response.json()["total"], 1)

    @staticmethod
    def receive_progress(socket):
        while True:
            message = socket.receive_json()
            if message["type"] != "heartbeat":
                return message

    def test_websocket_authentication_and_ownership(self):
        unauthorized = self.store.account("customer", own=False)
        for token in ("invalid-token", self.store.token(unauthorized)[0]):
            with self.connect(token) as socket, self.assertRaises(WebSocketDisconnect) as exc:
                socket.send_json({"type": "authenticate", "access_token": token})
                socket.receive_json()
            self.assertEqual(exc.exception.code, 1008)
        with self.assertRaises(WebSocketDisconnect):
            with self.connect(self.store.token(self.customer)[0], origin="http://unrelated.invalid"):
                self.fail("Untrusted origin was accepted")

    def test_websocket_commit_rollback_revocation_and_reconnect(self):
        customer_token, customer_sid = self.store.token(self.customer)
        provider_token, _ = self.store.token(self.provider)
        with self.connect(customer_token) as customer_socket, self.connect(provider_token) as provider_socket:
            for socket, token in ((customer_socket, customer_token), (provider_socket, provider_token)):
                socket.send_json({"type": "authenticate", "access_token": token})
                self.assertEqual(socket.receive_json()["data"]["status"], "accepted")
            self.store.fail_history = True
            headers = {"Authorization": f"Bearer {provider_token}"}
            failed = self.client.patch(self.path, headers=headers, json={"status": "on_the_way"})
            self.assertEqual(failed.status_code, 500)
            self.store.snapshot_read.clear()
            self.assertTrue(self.store.snapshot_read.wait(timeout=1), "Expected a snapshot poll after rollback")
            self.assertEqual(customer_socket.receive_json(), {"type": "heartbeat"})
            self.assertEqual(self.store.booking["status"], "accepted")
            self.store.fail_history = False
            updated = self.client.patch(self.path, headers=headers, json={"status": "on_the_way"})
            self.assertEqual(updated.status_code, 200)
            for socket in (customer_socket, provider_socket):
                update = self.receive_progress(socket)
                self.assertEqual(update["type"], "booking_progress")
                self.assertEqual(update["data"]["status"], "on_the_way")
                self.assertEqual(len(update["data"]["activities"]), 1)
            del self.store.sessions[customer_sid]
            with self.assertRaises(WebSocketDisconnect) as exc:
                self.receive_progress(customer_socket)
            self.assertEqual(exc.exception.code, 1008)
        token, _ = self.store.token(self.customer)
        with self.connect(token) as socket:
            socket.send_json({"type": "authenticate", "access_token": token})
            self.assertEqual(socket.receive_json()["data"]["status"], "on_the_way")
