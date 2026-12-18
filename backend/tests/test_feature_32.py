import asyncio
import json
import os
import unittest
from contextlib import ExitStack, asynccontextmanager, contextmanager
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
from pydantic import SecretStr, ValidationError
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
    from app.schemas.booking_dispute_schema import ResolveBookingDispute, SubmitBookingDispute
    from app.schemas.booking_request_schema import BookingAccount
    from app.schemas.booking_schema import CreateBookingRequest, UpdateBookingRequest
    from app.services import booking_progress_stream as stream
    from app.services import booking_completion_service as completion
    from app.services import booking_dispute_service as disputes
    from app.services import booking_request_service as service
    from app.services import booking_service as booking_writer
    from app.services import calendar_sync_service as calendar
    from app.services import otp_service as otp
    from app.services import payment_service
    from app.services import scheduling_service as scheduling
    from app.services import service_payment_verification as payments
    from app.services import stripe_checkout_service, stripe_refund_service
    from app.services import stripe_webhook_service
    from app.services.email_service import EmailDeliveryResult


ORIGIN = "http://testserver"
BASE = "/api/booking-requests"
APPOINTMENT = datetime(2030, 1, 7, 3, tzinfo=timezone.utc)
COMPLETION_CODE = "000042"


class PaymentOrderTests(unittest.TestCase):
    def test_stripe_refund_must_match_the_original_payment_and_saved_attempt(self):
        attempt = {
            "id": uuid4(), "booking_id": uuid4(), "refund_request_id": uuid4(),
            "stripe_refund_id": "re_fixture", "original_payment_intent_id": "pi_fixture",
            "amount_poisha": 11500, "currency": "bdt",
        }
        payload = {
            "id": "re_fixture", "payment_intent": "pi_fixture", "amount": 11500,
            "currency": "bdt", "status": "succeeded",
            "metadata": {
                "booking_id": str(attempt["booking_id"]), "transaction_id": str(attempt["id"]),
                "refund_request_id": str(attempt["refund_request_id"]),
            },
        }
        self.assertEqual(stripe_refund_service.verify_refund(payload, attempt, 409).status, "succeeded")
        for fields in (
            {"amount": 1}, {"currency": "usd"}, {"payment_intent": "pi_other"},
            {"id": "re_other"}, {"metadata": {}}, {"livemode": True},
        ):
            with self.subTest(fields=fields), self.assertRaises(HTTPException) as error:
                stripe_refund_service.verify_refund(dict(payload, **fields), attempt, 409)
            self.assertEqual(error.exception.status_code, 409)

    def test_checkout_requires_a_completed_booking_and_a_verified_otp(self):
        booking = {"booking_status": "completed", "payment_status": "unpaid", "service_count": 1,
                   "completion_verified_at": None}
        self.assertIsNotNone(payment_service.checkout_blocked_reason(booking, 11500))

        booking["completion_verified_at"] = APPOINTMENT
        for status in ("accepted", "on_the_way", "in_progress", "awaiting_otp"):
            with self.subTest(status=status):
                booking["booking_status"] = status
                self.assertIsNotNone(payment_service.checkout_blocked_reason(booking, 11500))

        booking["booking_status"] = "completed"
        self.assertIsNone(payment_service.checkout_blocked_reason(booking, 11500))

    def test_checkout_summary_blocks_retry_for_a_finished_or_stale_attempt(self):
        booking = {
            "booking_status": "completed", "payment_status": "pending", "service_count": 1,
            "completion_verified_at": APPOINTMENT, "checkout_session_id": "cs_test_fixture",
            "checkout_attempt_created_at": datetime.now(timezone.utc) - timedelta(days=2),
            "checkout_waiting_confirmation": True,
        }
        self.assertIn("confirmation is pending", payment_service.checkout_blocked_reason(booking, 11500))
        booking["checkout_waiting_confirmation"] = False
        self.assertIsNone(payment_service.checkout_blocked_reason(booking, 11500))
        booking["checkout_session_id"] = None
        self.assertEqual(payment_service.checkout_blocked_reason(booking, 11500), payment_service.CHECKOUT_REVIEW_MESSAGE)
        booking["checkout_attempt_created_at"] = datetime.now(timezone.utc)
        self.assertIsNone(payment_service.checkout_blocked_reason(booking, 11500))

    def test_stripe_event_time_detects_payment_made_before_otp(self):
        booking = {"booking_status": "completed", "completion_verified_at": APPOINTMENT}
        verified_second = int(APPOINTMENT.timestamp())
        self.assertFalse(stripe_webhook_service.payment_follows_completion(booking, verified_second - 1))
        self.assertTrue(stripe_webhook_service.payment_follows_completion(booking, verified_second))


class CheckoutRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_event_lookup_follows_pagination_and_ignores_other_or_unpaid_sessions(self):
        session = stripe_checkout_service.StripeSession(
            id="cs_test_original", client_reference_id=str(uuid4()), status="complete", payment_status="paid",
            mode="payment", livemode=False, currency="bdt", amount_total=11500, created=1800000000,
        )
        event = {
            "id": "evt_recovered",
            "data": {"object": {"id": session.id, "payment_status": "paid"}},
        }

        def respond(request):
            self.assertEqual(request.url.params["type"], "checkout.session.completed")
            self.assertEqual(request.url.params["created[gte]"], str(session.created))
            if request.url.params.get("starting_after") == "evt_unpaid":
                return httpx.Response(200, json={"data": [event], "has_more": False})
            return httpx.Response(200, json={"data": [
                {"id": "evt_other", "data": {"object": {"id": "cs_test_other", "payment_status": "paid"}}},
                {"id": "evt_unpaid", "data": {"object": {"id": session.id, "payment_status": "unpaid"}}},
            ], "has_more": True})

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch.object(stripe_checkout_service.httpx, "AsyncClient", return_value=client):
            recovered = await stripe_checkout_service.find_checkout_completion_event("sk_test_fixture", session)
        self.assertEqual(recovered, event)


@contextmanager
def completion_fixture(store):
    async def deliver(**_):
        assert not store.lock.locked()
        assert store.booking["status"] == "awaiting_otp"
        assert any(row["delivery_status"] == "pending" for row in store.otps.values())
        return EmailDeliveryResult("accepted", "<message@example.com>")

    with ExitStack() as stack:
        payment = AsyncMock(return_value=None)
        stack.enter_context(patch.object(payments, "verify_service_payment", payment))
        stack.enter_context(patch.object(disputes, "booking_transaction", store.transaction))
        for module in (completion, otp):
            stack.enter_context(patch.object(module, "booking_transaction", store.transaction))
            stack.enter_context(patch.object(module, "email_is_configured", return_value=True))
        stack.enter_context(patch.object(otp.settings, "otp_hash_secret", SecretStr("otp-test-only")))
        stack.enter_context(patch.object(otp, "generate_otp", side_effect=[COMPLETION_CODE, "000043"]))
        send = stack.enter_context(patch.object(otp, "send_email", side_effect=deliver))
        yield payment, send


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

    def scalar_one(self):
        assert len(self.rows) == 1
        return self.one()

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
        self.otps = {}
        self.dispute_status = None
        self.disputes = {}
        self.fail_invalidation = False
        self.fail_evidence = False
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
                self.otps = transaction.otps
                self.disputes = transaction.disputes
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
        self.otps = deepcopy(store.otps)
        self.disputes = deepcopy(store.disputes)

    async def scalar(self, statement, params):
        sql = str(statement)
        if "SELECT id FROM providers" in sql:
            return self.booking["provider_id"]
        if "SELECT email FROM customers" in sql:
            assert params["customer_id"] == self.booking["customer_id"]
            return "registered@example.com"
        if "UPDATE public.otps" in sql and "status = 'verified'" in sql:
            row = self.otps[params["otp_id"]]
            if not (
                row["status"] == "active" and row["deleted_at"] is None
                and row["type"] == "booking_completion" and row["booking_id"] == params["booking_id"]
                and row["requested_by_provider_id"] == params["provider_id"]
                and row["expires_at"] > params["now"] and row["delivery_status"] in ("sent", "unknown")
            ):
                return None
            row.update(
                status="verified", verified_at=params["now"], deleted_at=params["now"],
                verified_by_provider_id=params["provider_id"],
            )
            row["history"].extend(json.loads(params["history"]))
            return row["otp_id"]
        if "UPDATE service_execution_records" in sql:
            if (
                self.execution is not None and self.execution["completed_at"] is None
                and self.execution["started_at"] <= params["instant"]
            ):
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
        if "public.booking_disputes" in sql and "jsonb_array_elements(d.history)" not in sql:
            return self.dispute_query(sql, params)
        if "previous.status = 'invalidated'" in sql:
            linked = {row["previous_otp_id"] for row in self.otps.values()}
            matches = [row for row in self.otps.values() if row["status"] == "invalidated" and row["otp_id"] not in linked]
            return Result(*matches[-1:])
        if "FROM public.otps" in sql and "FOR UPDATE" in sql:
            assert "type = 'booking_completion'" in sql
            rows = [
                row for row in self.otps.values() if row["booking_id"] == params["booking_id"]
                and row["deleted_at"] is None and row["status"] in ("active", "blocked")
            ]
            assert len(rows) <= 1
            return Result(*rows)
        if "FROM public.otps" in sql and "status = 'verified'" in sql:
            return Result(*(
                {"delivery_status": row["delivery_status"], "expires_at": row["expires_at"]}
                for row in self.otps.values() if row["booking_id"] == params["id"] and row["status"] == "verified"
            ))
        if "SELECT otp_id, otp_hash FROM public.otps" in sql:
            return Result(*(row for row in self.otps.values() if row["booking_id"] == params["booking_id"]))
        if "INSERT INTO public.otps" in sql:
            assert not any(row["deleted_at"] is None for row in self.otps.values())
            self.otps[params["otp_id"]] = {
                **params, "created_at": params["now"], "status": "active", "type": "booking_completion",
                "requested_by_provider_id": params["provider_id"], "delivery_status": "pending",
                "hash_key_version": 1, "deleted_at": None, "blocked_until": None,
                "history": json.loads(params["history"]),
            }
            return Result()
        if "UPDATE public.otps" in sql:
            if "SET status = 'invalidated'" in sql:
                if self.store.fail_invalidation:
                    raise HTTPException(500, "Simulated invalidation failure")
                for row in self.otps.values():
                    if row["status"] in ("active", "blocked"):
                        row.update(status="invalidated", deleted_at=params["now"])
                        row["history"].extend(json.loads(params["history"]))
                return Result()
            row = self.otps[params["otp_id"]]
            if "delivery_status" in params:
                if row["delivery_status"] == "pending":
                    row.update(delivery_status=params["delivery_status"], delivery_message_id=params["message_id"])
            else:
                row["history"].extend(json.loads(params["history"]))
                row["status"] = params["status"]
                if "resend_count" in params:
                    row.update({key: params[key] for key in (
                        "resend_count", "wrong_attempt_count", "blocked_at", "blocked_until",
                    )})
                    if row["deleted_at"] is not None:
                        row["deleted_at"] = params["now"]
                else:
                    row["deleted_at"] = params["now"]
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
            if params["status"] in ("on_the_way", "in_progress", "completed"):
                assert not any(row["status"] == params["status"] for row in self.history)
            if self.store.fail_history:
                raise HTTPException(500, "Simulated history write failure")
            self.history.append({**params, "history_id": str(uuid4())})
            return Result()
        if "FROM service_activities" in sql:
            return self.progress(sql, params)
        if "b.status AS booking_status" in sql:
            return Result(*(
                {**self.booking, "booking_status": self.booking["status"], "id": entry["history_id"],
                 "status": entry["status"], "changed_by": "customer" if entry["customer"] else "provider",
                 "changed_at": entry["changed_at"], "reason": entry["reason"]}
                for entry in self.status_history()
            ))
        if "h.changed_by_customer IS FALSE" in sql:
            if params["account_id"] != self.booking["customer_id"]:
                return Result()
            notices = [
                {"id": f"status:{entry['history_id']}", "booking_id": entry["id"],
                 "status": entry["status"], "changed_at": entry["changed_at"], "service_name": "Your booked service"}
                for entry in reversed(self.status_history()) if not entry["customer"]
            ]
            return Result(*notices[:params["limit"]])
        if "COUNT(*) FILTER" in sql:
            assert params["id"] == self.booking["provider_id"]
            statuses = ("pending", "accepted", "on_the_way", "in_progress", "awaiting_otp", "completed", "declined", "cancelled")
            assert all(f"status = '{status}'" in sql for status in statuses)
            return Result({"total": 1, **{status: int(self.booking["status"] == status) for status in statuses}})
        raise AssertionError(sql)

    def status_history(self):
        rework = {
            event["at"]: {"id": row["booking_id"], "history_id": str(row["dispute_id"]), "status": "in_progress",
                          "customer": False, "reason": "Service resumed after dispute review.",
                          "changed_at": datetime.fromisoformat(event["at"]), "actor_id": row["provider_id"],
                          "previous_status": "awaiting_otp", "rework": True}
            for row in self.disputes.values() for event in row["history"] if event["event"] == "rework_started"
        }
        return sorted([*rework.values(), *self.history], key=lambda entry: entry["changed_at"])

    def dispute_query(self, sql, params):
        rows = list(self.disputes.values())
        if "COUNT(*) AS total" in sql:
            statuses = ("pending", "under_review", "resolved", "rejected")
            return Result({"total": len(rows), **{
                status: sum(row["status"] == status for row in rows) for status in statuses
            }})
        pending_rework = [
            row for row in rows if row["status"] == "resolved" and row["resolution"] == "rework_required"
            and not any(event["event"] == "rework_started" for event in row["history"])
        ]
        if "bool_or" in sql:
            return Result({
                "dispute_active": self.store.dispute_status in disputes.OPEN_DISPUTE_STATUSES
                or any(row["status"] in disputes.OPEN_DISPUTE_STATUSES for row in rows),
                "rework_required": bool(pending_rework),
                "refund_referral": any(row["status"] == "resolved" and row["resolution"] == "refund_referral" for row in rows),
            })
        if "INSERT INTO public.booking_disputes" in sql:
            assert "ON CONFLICT (booking_id)" in sql
            if any(row["status"] in disputes.OPEN_DISPUTE_STATUSES for row in rows):
                return Result()
            dispute_id = uuid4()
            row = {
                **params, "dispute_id": dispute_id, "status": "pending", "attachment_paths": [],
                "created_at": params["now"], "updated_at": params["now"], "history": json.loads(params["history"]),
                "resolution": None, "resolution_note": None, "resolved_at": None,
                "review_started_at": None, "reviewed_by_admin_id": None,
            }
            self.disputes[dispute_id] = row
            return Result(row)
        if "UPDATE public.booking_disputes" in sql:
            if "rework_started" in sql:
                for row in pending_rework:
                    row["history"].extend(json.loads(params["history"]))
                return Result()
            row = self.disputes[params["dispute_id"]]
            if "attachment_paths" in sql:
                if self.store.fail_evidence:
                    raise HTTPException(500, "Simulated evidence write failure")
                row["attachment_paths"].extend(params["paths"])
            elif "review_started_at" in sql:
                row.update(status="under_review", reviewed_by_admin_id=params["admin_id"], review_started_at=params["now"])
            else:
                row.update(status=params["status"], resolution=params["resolution"],
                           resolution_note=params["note"], resolved_at=params["now"])
            row["history"].extend(json.loads(params["history"]))
            row["updated_at"] = self.store.clock
            return Result(row)
        if "dispute_id" in params:
            row = self.disputes.get(params["dispute_id"])
            return Result(row) if row and ("booking_id" not in params or params["booking_id"] == row["booking_id"]) else Result()
        if "status" in params:
            rows = [row for row in rows if params["status"] is None or params["status"] == row["status"]]
            return Result(*rows[params["offset"]:params["offset"] + params["limit"]])
        return Result(*reversed(rows))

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
            {"activity_id": ("rework:" if entry.get("rework") else "status:") + entry["history_id"], "activity_type": "status_changed",
             "occurred_at": entry["changed_at"], "actor_role": "customer" if entry["customer"] else "provider",
             "actor_id": entry["actor_id"], "previous_status": entry["previous_status"],
             "new_status": entry["status"], "reason": entry["reason"]}
            for entry in self.status_history()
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
        self.patches.enter_context(patch.object(service, "ensure_conversation_for_booking", new_callable=AsyncMock))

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
            "on_the_way": {"in_progress"}, "in_progress": {"awaiting_otp"}, "awaiting_otp": {"completed"},
        }
        for current in BookingStatus.__args__:
            for target in BookingStatus.__args__:
                with self.subTest(current=current, target=target):
                    self.assertEqual(transition_error(current, target, appointment_start=APPOINTMENT,
                                     now=APPOINTMENT) is None, target in expected.get(current, set()))

    async def test_accept_on_way_start_complete_and_duration(self):
        booking_id = self.store.booking_id
        await service.accept_booking(booking_id, self.provider)
        self.calendar_sync.assert_awaited_once_with(booking_id)
        await service.update_service_progress(booking_id, self.provider, "on_the_way")
        self.assertIsNone(self.store.execution)
        self.store.clock = APPOINTMENT
        with patch.object(payments, "verify_service_payment", new=AsyncMock(return_value=None)) as verify:
            await service.update_service_progress(booking_id, self.provider, "in_progress")
            verify.assert_not_awaited()
        self.store.clock += timedelta(minutes=27, seconds=3)
        with completion_fixture(self.store):
            await completion.request_completion(booking_id, self.provider)
            await completion.verify_completion(booking_id, self.provider, COMPLETION_CODE)
        for account in (self.customer, self.provider):
            progress = await service.get_booking_progress(booking_id, account)
            self.assertEqual(progress["duration_seconds"], 1623)
            self.assertEqual(progress["started_at"], APPOINTMENT)
            self.assertEqual(progress["completed_at"], self.store.clock)
            self.assertEqual(progress["slot_numbers"], [1, 2])
        self.assertEqual([row["status"] for row in self.store.history],
                         ["accepted", "on_the_way", "in_progress", "awaiting_otp", "completed"])
        self.assertEqual([row["previous_status"] for row in self.store.history],
                         ["pending", "accepted", "on_the_way", "in_progress", "awaiting_otp"])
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

    async def test_concurrent_verification_consumes_the_code_once(self):
        self.store.booking["status"] = "in_progress"
        self.store.execution = {"started_at": APPOINTMENT, "completed_at": None}
        self.store.clock = APPOINTMENT + timedelta(minutes=5)
        with completion_fixture(self.store):
            await completion.request_completion(self.store.booking_id, self.provider)
            outcomes = await asyncio.gather(
                *(completion.verify_completion(self.store.booking_id, self.provider, COMPLETION_CODE) for _ in range(2)),
                return_exceptions=True,
            )
        self.assertCountEqual(
            [result.status_code if isinstance(result, HTTPException) else result["status"] for result in outcomes],
            [409, "completed"],
        )
        self.assertEqual([row["status"] for row in self.store.history], ["awaiting_otp", "completed"])
        row, = self.store.otps.values()
        self.assertEqual(row["status"], "verified")
        self.assertEqual(row["verified_at"], row["deleted_at"])
        self.assertEqual(row["verified_by_provider_id"], self.provider.account_id)
        self.assertEqual(self.store.execution["completed_at"], row["verified_at"])

    async def test_dispute_and_verification_race_has_one_winner(self):
        for dispute_first in (True, False):
            with self.subTest(dispute_first=dispute_first):
                store = Store("in_progress")
                store.clock = APPOINTMENT
                store.execution = {"started_at": APPOINTMENT, "completed_at": None}
                provider, customer = store.account("provider"), store.account("customer")
                with completion_fixture(store):
                    await completion.request_completion(store.booking_id, provider)
                    report = disputes.submit_dispute(store.booking_id, customer, SubmitBookingDispute(description="Unfinished"))
                    check = completion.verify_completion(store.booking_id, provider, COMPLETION_CODE)
                    operations = (report, check) if dispute_first else (check, report)
                    winner, denied = await asyncio.gather(*operations, return_exceptions=True)
                self.assertEqual(denied.status_code, 409)
                row, = store.otps.values()
                if dispute_first:
                    self.assertEqual((winner["status"], store.booking["status"], row["status"]),
                                     ("pending", "awaiting_otp", "invalidated"))
                else:
                    self.assertEqual((winner["status"], row["status"], store.disputes), ("completed", "verified", {}))

    async def test_review_decisions_and_fresh_otp_keep_security_history(self):
        for resolution in ("resume_completion", "rework_required", "refund_referral", "dismissed"):
            with self.subTest(resolution=resolution):
                store = Store("in_progress")
                store.clock = APPOINTMENT
                started_at = APPOINTMENT - timedelta(minutes=10)
                store.execution = {"started_at": started_at, "completed_at": None}
                provider, customer = store.account("provider"), store.account("customer")
                admin = BookingAccount(account_type="admin", account_id=uuid4())
                queue_refund = AsyncMock()
                with (
                    completion_fixture(store) as (payment, _),
                    patch.object(service, "booking_transaction", store.transaction),
                    patch.object(disputes, "queue_dispute_refund", queue_refund),
                ):
                    await completion.request_completion(store.booking_id, provider)
                    original, = store.otps.values()
                    original["wrong_attempt_count"] = 3
                    payment.reset_mock()
                    payment.return_value = None
                    opened = await disputes.submit_dispute(store.booking_id, customer, SubmitBookingDispute(description="Unfinished"))
                    payment.assert_not_awaited()
                    payment.return_value = True
                    dispute_id = opened["dispute_id"]
                    with self.assertRaises(HTTPException) as forbidden:
                        await disputes.start_dispute_review(provider, dispute_id)
                    self.assertEqual(forbidden.exception.status_code, 403)
                    for note in (" ", "..."):
                        with self.assertRaises(ValidationError):
                            ResolveBookingDispute(resolution=resolution, resolution_note=note)
                    decision = ResolveBookingDispute(resolution=resolution, resolution_note="Reviewed the evidence.")
                    with self.assertRaisesRegex(HTTPException, "Start review"):
                        await disputes.resolve_dispute(admin, dispute_id, decision)
                    listed = await disputes.list_admin_disputes(admin, "pending", page=1, limit=10)
                    self.assertEqual([row["dispute_id"] for row in listed["disputes"]], [dispute_id])
                    reviewed = await disputes.start_dispute_review(admin, dispute_id)
                    self.assertEqual(reviewed["reviewed_by_admin_id"], admin.account_id)
                    self.assertEqual(reviewed["review_started_at"], APPOINTMENT)
                    with self.assertRaisesRegex(HTTPException, "Only a pending"):
                        await disputes.start_dispute_review(admin, dispute_id)
                    store.clock += timedelta(seconds=30)
                    resolved = await disputes.resolve_dispute(admin, dispute_id, decision)
                    detail = await disputes.get_admin_dispute(admin, dispute_id, None)
                    self.assertEqual(detail["resolution"], resolution)
                    self.assertEqual(resolved["status"], "rejected" if resolution == "dismissed" else "resolved")
                    self.assertEqual(resolved["history"][-1]["actor_role"], "admin")
                    with self.assertRaisesRegex(HTTPException, "Start review"):
                        await disputes.resolve_dispute(admin, dispute_id, decision)
                    self.assertEqual(store.booking["status"], "awaiting_otp")
                    self.assertEqual([row["status"] for row in store.history], ["awaiting_otp"])
                    if resolution == "refund_referral":
                        queue_refund.assert_awaited_once()
                        self.assertEqual(queue_refund.await_args.args[1], store.booking_id)
                        with self.assertRaisesRegex(HTTPException, "refund referral"):
                            await otp.request_booking_otp(store.booking_id, provider)
                        self.assertTrue((await completion.get_completion_status(store.booking_id, provider))["refund_referral"])
                        continue
                    queue_refund.assert_not_awaited()
                    if resolution == "rework_required":
                        with self.assertRaisesRegex(HTTPException, "Additional work"):
                            await otp.request_booking_otp(store.booking_id, provider)
                        await service.update_service_progress(store.booking_id, provider, "in_progress")
                        self.assertEqual([row["status"] for row in store.history], ["awaiting_otp"])
                        progress = await service.get_booking_progress(store.booking_id, provider)
                        self.assertEqual(progress["activities"][-1]["new_status"], "in_progress")
                        self.assertEqual(progress["activities"][-1]["actor_id"], provider.account_id)
                        history = await service.get_booking_history(store.booking_id, customer)
                        self.assertEqual(history["history"][-1]["status"], "in_progress")
                        notices = await service.get_customer_booking_notifications(customer)
                        self.assertEqual(notices["notifications"][0]["status"], "in_progress")
                        self.assertEqual(store.execution, {"started_at": started_at, "completed_at": None})
                        await completion.request_completion(store.booking_id, provider)
                    else:
                        self.assertTrue((await completion.get_completion_status(store.booking_id, provider))["fresh_otp_allowed"])
                        with patch.object(otp, "generate_otp", side_effect=[COMPLETION_CODE, "000043"]) as generate:
                            await otp.request_booking_otp(store.booking_id, provider)
                        self.assertEqual(generate.call_count, 2)
                    previous, fresh = store.otps.values()
                    self.assertEqual((previous["status"], fresh["status"]), ("invalidated", "active"))
                    self.assertEqual((fresh["previous_otp_id"], fresh["wrong_attempt_count"]), (previous["otp_id"], 3))
                    self.assertNotEqual(previous["otp_hash"], fresh["otp_hash"])

    async def test_dispute_preserves_otp_blocks_and_can_trigger_a_new_limit_block(self):
        for already_blocked in (True, False):
            with self.subTest(already_blocked=already_blocked):
                store = Store("in_progress")
                store.clock = APPOINTMENT
                provider, customer = store.account("provider"), store.account("customer")
                admin = BookingAccount(account_type="admin", account_id=uuid4())
                with completion_fixture(store):
                    await completion.request_completion(store.booking_id, provider)
                    row, = store.otps.values()
                    row.update(otp_count=5, resend_count=4, wrong_attempt_count=3)
                    if already_blocked:
                        row.update(status="blocked", blocked_at=APPOINTMENT, blocked_until=APPOINTMENT + timedelta(seconds=300))
                    opened = await disputes.submit_dispute(store.booking_id, customer, SubmitBookingDispute(description="Unfinished"))
                    dispute_id = opened["dispute_id"]
                    await disputes.start_dispute_review(admin, dispute_id)
                    await disputes.resolve_dispute(admin, dispute_id, ResolveBookingDispute(
                        resolution="resume_completion", resolution_note="Resume after review.",
                    ))
                    store.clock += timedelta(seconds=30)
                    blocked = await otp.request_booking_otp(store.booking_id, provider)
                    self.assertEqual((blocked.outcome, blocked.retry_after_seconds), ("blocked", 270 if already_blocked else 300))
                    row, = store.otps.values()
                    self.assertEqual(row["status"], "invalidated")
                    self.assertEqual(row["resend_count"], 4 if already_blocked else 5)
                    self.assertEqual(row["wrong_attempt_count"], 3)
                    self.assertEqual(row["history"][1]["outcome"], "dispute_opened")
                    store.clock = row["blocked_until"]
                    await otp.request_booking_otp(store.booking_id, provider)
                    previous, fresh = store.otps.values()
                    self.assertEqual((fresh["previous_otp_id"], fresh["wrong_attempt_count"]), (previous["otp_id"], 0))

    async def test_start_requires_scheduled_time_and_allows_unpaid_booking(self):
        self.store.booking["status"] = "on_the_way"
        booking_id = self.store.booking_id
        with patch.object(payments, "verify_service_payment", new=AsyncMock(return_value=False)) as verify:
            with self.assertRaisesRegex(HTTPException, "scheduled appointment time"):
                await service.update_service_progress(booking_id, self.provider, "in_progress")
            self.assertEqual(self.store.history, [])
            self.assertIsNone(self.store.execution)
            self.store.clock = APPOINTMENT
            result = await service.update_service_progress(booking_id, self.provider, "in_progress")
            self.assertEqual(result["status"], "in_progress")
            verify.assert_not_awaited()

    async def test_provider_eligibility_uses_the_snapshot_database_time(self):
        self.store.booking["status"] = "on_the_way"
        with patch.object(payments, "verify_service_payment", new=AsyncMock(return_value=True)) as verify:
            before = await service.get_booking_progress(self.store.booking_id, self.provider)
            self.assertIsNone(before["provider_progress"]["next_status"])
            verify.assert_not_awaited()
            self.store.clock = APPOINTMENT
            at_start = await service.get_booking_progress(self.store.booking_id, self.provider)
            self.assertEqual(at_start["provider_progress"]["next_status"], "in_progress")
            verify.assert_not_awaited()

    async def test_bad_transition_and_unrelated_accounts(self):
        self.store.booking["status"] = "accepted"
        for account, target, status in (
            (self.provider, "completed", 422), (self.provider, "in_progress", 409),
            (self.customer, "on_the_way", 403),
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
        with patch.object(payments, "verify_service_payment", new=AsyncMock(return_value=True)):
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
        self.assertNotIn("'cancelled'", scheduling.SLOT_RESERVING_STATUS_SQL)
        for status in ("awaiting_otp", "completed"):
            with self.subTest(status=status):
                self.assertIn(f"'{status}'", scheduling.SLOT_RESERVING_STATUS_SQL)
                booking = {**self.store.booking, "status": status}
                slots = {slot["slot_number"]: slot["status"] for slot, _ in scheduling.daily_slots(
                    APPOINTMENT.date(), {1: booking, 2: booking},
                )}
                self.assertEqual(slots, {1: "occupied", 2: "occupied", 3: "free", 4: "free"})
                self.assertIsNotNone(scheduling.cancellation_restriction(status, timedelta(days=1)))
                with self.assertRaises(HTTPException):
                    scheduling.require_reschedulable(booking, self.store.clock)
        event_booking = {**self.store.booking, "status": "awaiting_otp", "subtotal": 0, "platform_fee": 0, "tax_amount": 0,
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
        self.assertIn("'on_the_way', 'in_progress', 'awaiting_otp', 'completed'", str(self.db.execute.await_args.args[0]))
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

    def completion_setup(self):
        self.store.booking["status"] = "in_progress"
        self.store.execution = {"started_at": APPOINTMENT, "completed_at": None}
        self.store.clock = APPOINTMENT + timedelta(minutes=27)
        self.completion_path = f"{BASE}/{self.store.booking_id}/completion"
        self.provider_headers = self.store.headers(self.provider)
        return self.enterContext(completion_fixture(self.store))

    def request_completion(self):
        return self.client.patch(self.path, headers=self.provider_headers, json={"status": "awaiting_otp"})

    def verify_completion(self, code=COMPLETION_CODE):
        return self.client.post(f"{self.completion_path}/verify", headers=self.provider_headers, json={"otp": code})

    def test_dispute_submission_auth_invalidation_and_rollback(self):
        payment, send = self.completion_setup()
        self.assertEqual(self.request_completion().status_code, 200)
        path = f"{BASE}/{self.store.booking_id}/disputes"
        body = {"description": "  The service is incomplete.  "}
        customer_headers = self.store.headers(self.customer)
        other_headers = self.store.headers(self.store.account("customer", own=False))
        self.assertEqual(self.client.post(path, json=body).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.provider_headers, json=body).status_code, 403)
        self.assertEqual(self.client.post(path, headers=other_headers, json=body).status_code, 403)
        self.assertEqual(self.client.get(path, headers=other_headers).status_code, 404)
        self.assertEqual(self.client.post(path, headers=customer_headers, json={"description": " \n "}).status_code, 422)
        self.assertEqual(self.client.post(path, headers=customer_headers, json={**body, "provider_id": str(uuid4())}).status_code, 422)
        self.store.fail_invalidation = True
        self.assertEqual(self.client.post(path, headers=customer_headers, json=body).status_code, 500)
        self.assertEqual(self.store.disputes, {})
        self.assertEqual(next(iter(self.store.otps.values()))["status"], "active")

        self.store.fail_invalidation = False
        payment.reset_mock()
        payment.return_value = None
        created = self.client.post(path, headers=customer_headers, json=body)
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["description"], body["description"].strip())
        self.assertEqual(created.json()["status"], "pending")
        self.assertNotIn("actor_id", created.json()["history"][0])
        payment.assert_not_awaited()
        row, = self.store.otps.values()
        self.assertEqual((row["status"], row["deleted_at"]), ("invalidated", self.store.clock))
        self.assertEqual(row["history"][-1]["event"], "invalidated")
        self.assertEqual(self.client.post(path, headers=customer_headers, json=body).status_code, 409)
        self.assertEqual(self.client.get(path, headers=self.provider_headers).json()["disputes"], [created.json()])
        flags = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertEqual(flags["otp_status"], "invalidated")
        self.assertTrue(flags["dispute_active"])
        self.assertFalse(flags["fresh_otp_allowed"])
        self.assertEqual(self.verify_completion().status_code, 409)
        self.assertEqual(self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers).status_code, 409)
        send.assert_awaited_once()
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertFalse(any("admin" in path and "dispute" in path for path in paths))

    def test_dispute_images_require_private_storage_and_booking_ownership(self):
        self.completion_setup()
        self.store.booking["status"] = "awaiting_otp"
        path = f"{BASE}/{self.store.booking_id}/disputes"
        customer_headers = self.store.headers(self.customer)
        created = self.client.post(path, headers=customer_headers, json={"description": "Unfinished"}).json()
        attachments = f"{path}/{created['dispute_id']}/attachments"
        image = ("evidence.png", b"\x89PNG\r\n\x1a\n" + b"example", "image/png")
        bucket = SimpleNamespace(
            upload=AsyncMock(), remove=AsyncMock(),
            create_signed_url=AsyncMock(return_value={"signedURL": "https://example.invalid/signed"}),
        )
        storage = SimpleNamespace(get_bucket=AsyncMock(return_value=SimpleNamespace(public=True)),
                                  from_=lambda _: bucket)
        self.client.app.state.supabase = SimpleNamespace(storage=storage)
        for headers in (self.provider_headers, self.store.headers(self.store.account("customer", own=False))):
            self.assertEqual(self.client.post(attachments, headers=headers, files=[("files", image)]).status_code, 403)
        self.assertEqual(self.client.post(attachments, headers=customer_headers, files=[("files", image)]).status_code, 503)
        bucket.upload.assert_not_awaited()
        storage.get_bucket.return_value.public = False
        wrong_type = (image[0], image[1], "image/jpeg")
        self.assertEqual(self.client.post(attachments, headers=customer_headers, files=[("files", wrong_type)]).status_code, 400)

        bucket.upload.side_effect = [None, RuntimeError("Storage failure")]
        failed = self.client.post(attachments, headers=customer_headers, files=[("files", image), ("files", image)])
        self.assertEqual(failed.status_code, 502)
        bucket.remove.assert_awaited_once_with([call.args[0] for call in bucket.upload.await_args_list])
        bucket.upload.side_effect = None
        bucket.remove.reset_mock()
        self.store.fail_evidence = True
        failed = self.client.post(attachments, headers=customer_headers, files=[("files", image)])
        self.assertEqual(failed.status_code, 500)
        bucket.remove.assert_awaited_once_with([bucket.upload.await_args.args[0]])
        self.store.fail_evidence = False
        added = self.client.post(attachments, headers=customer_headers, files=[("files", image)])
        self.assertEqual(added.status_code, 200, added.text)
        self.assertEqual(added.json()["attachments"], [{"url": "https://example.invalid/signed"}])
        row, = self.store.disputes.values()
        self.assertTrue(row["attachment_paths"][0].startswith(f"disputes/{self.store.booking_id}/{row['dispute_id']}/"))
        row["attachment_paths"].append(f"disputes/{uuid4()}/{row['dispute_id']}/{uuid4().hex}.png")
        bucket.create_signed_url.reset_mock()
        provider_view = self.client.get(path, headers=self.provider_headers).json()["disputes"][0]
        self.assertEqual(provider_view["attachments"], [{"url": "https://example.invalid/signed"}, {"url": None}])
        bucket.create_signed_url.assert_awaited_once_with(row["attachment_paths"][0], 3600)
        self.assertNotIn("attachment_paths", provider_view)

    def test_completion_resend_status_and_committed_progress(self):
        _, send = self.completion_setup()
        token, _ = self.store.token(self.customer)
        with self.connect(token) as socket:
            socket.send_json({"type": "authenticate", "access_token": token})
            self.assertEqual(socket.receive_json()["data"]["status"], "in_progress")
            initial = self.request_completion()
            self.assertEqual(initial.status_code, 200, initial.text)
            self.assertEqual(initial.json()["otp"]["delivery_status"], "sent")
            self.assertNotIn("otp_id", initial.json()["otp"])
            self.assertEqual(self.receive_progress(socket)["data"]["status"], "awaiting_otp")

            self.assertEqual(self.request_completion().status_code, 409)
            cooldown = self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers)
            self.assertEqual(cooldown.status_code, 429)
            self.assertEqual(cooldown.headers["Retry-After"], "30")
            self.assertEqual(cooldown.json()["detail"]["outcome"], "cooldown")
            send.assert_awaited_once()

            participant_status = self.client.get(self.completion_path, headers=self.store.headers(self.customer)).json()
            self.assertEqual((participant_status["otp_status"], participant_status["resend_cooldown_seconds"]), ("active", 30))
            self.assertFalse(participant_status["verification_allowed"])
            self.store.clock += timedelta(seconds=30)
            provider_status = self.client.get(self.completion_path, headers=self.provider_headers).json()
            self.assertTrue(provider_status["resend_allowed"])
            self.assertTrue(provider_status["verification_allowed"])
            with patch.object(otp, "generate_otp", side_effect=[COMPLETION_CODE, "000043"]) as generate:
                resend = self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers)
            self.assertEqual(generate.call_count, 2)
            self.assertEqual(resend.status_code, 200)
            self.assertEqual(resend.json()["otp"]["outcome"], "issued")
            self.assertEqual(send.await_count, 2)
            previous, current = self.store.otps.values()
            self.assertEqual((previous["status"], current["previous_otp_id"]), ("replaced", previous["otp_id"]))
            self.assertEqual(self.verify_completion().status_code, 422)
            self.assertEqual(self.store.otps[current["otp_id"]]["wrong_attempt_count"], 1)
            verified = self.verify_completion("000043")
            self.assertEqual(verified.json(), {"booking_id": str(self.store.booking_id), "status": "completed"})
            self.assertEqual(self.receive_progress(socket)["data"]["status"], "completed")

        self.assertEqual(self.verify_completion("000043").status_code, 409)
        status = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertEqual(status["otp_status"], "verified")
        self.assertFalse(status["verification_allowed"])
        notices = self.client.get(f"{BASE}/notifications", headers=self.store.headers(self.customer)).json()
        self.assertEqual([notice["status"] for notice in notices["notifications"]], ["completed", "awaiting_otp"])

    def test_provider_can_start_resend_and_verify_before_payment(self):
        payment, send = self.completion_setup()
        self.store.booking["status"] = "on_the_way"
        self.store.execution = None

        started = self.client.patch(self.path, headers=self.provider_headers, json={"status": "in_progress"})
        self.assertEqual(started.status_code, 200, started.text)
        issued = self.request_completion()
        self.assertEqual(issued.status_code, 200, issued.text)
        self.store.clock += timedelta(seconds=30)
        status = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertTrue(status["resend_allowed"])
        self.assertTrue(status["verification_allowed"])
        resend = self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers)
        self.assertEqual(resend.status_code, 200, resend.text)
        self.assertEqual(self.verify_completion("000043").json()["status"], "completed")
        self.assertEqual([row["status"] for row in self.store.history], ["in_progress", "awaiting_otp", "completed"])
        self.assertEqual(send.await_count, 2)
        payment.assert_not_awaited()

    def test_status_allows_fifth_resend_until_the_block_is_recorded(self):
        self.completion_setup()
        self.assertEqual(self.request_completion().status_code, 200)
        row, = self.store.otps.values()
        row.update(otp_count=5, resend_count=4)
        self.store.clock += timedelta(seconds=30)
        status = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertTrue(status["resend_allowed"])
        self.assertFalse(status["resend_limit_reached"])
        blocked = self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "300")
        status = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertFalse(status["resend_allowed"])
        self.assertTrue(status["resend_limit_reached"])
        self.assertEqual(status["block_remaining_seconds"], 300)

    def test_completion_authorization_and_direct_completion_bypass(self):
        _, send = self.completion_setup()
        self.assertEqual(
            self.client.patch(self.path, headers=self.provider_headers, json={"status": "completed"}).status_code, 422,
        )
        for method, path, body in (
            ("PATCH", self.path, {"status": "awaiting_otp"}),
            ("POST", f"{self.completion_path}/resend", None),
            ("POST", f"{self.completion_path}/verify", {"otp": COMPLETION_CODE}),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.request(method, path, json=body).status_code, 401)
                for account in (self.customer, self.store.account("provider", own=False)):
                    response = self.client.request(method, path, headers=self.store.headers(account), json=body)
                    self.assertEqual(response.status_code, 403)
        stranger = self.store.account("customer", own=False)
        self.assertEqual(self.client.get(self.completion_path, headers=self.store.headers(stranger)).status_code, 403)
        self.assertEqual(self.store.booking["status"], "in_progress")
        send.assert_not_awaited()

    def test_disputes_and_configuration_gate_completion(self):
        payment, send = self.completion_setup()
        for state in ("pending", "under_review"):
            self.store.dispute_status = state
            self.assertEqual(self.request_completion().status_code, 409)
        self.store.dispute_status = None
        with patch.object(otp, "email_is_configured", return_value=False):
            self.assertEqual(self.request_completion().status_code, 503)
        with patch.object(otp.settings, "otp_hash_secret", SecretStr("")):
            self.assertEqual(self.request_completion().status_code, 503)
        self.assertEqual(self.store.otps, {})
        self.assertEqual(self.store.history, [])
        send.assert_not_awaited()
        self.assertEqual(self.request_completion().status_code, 200)

        self.store.dispute_status = "under_review"
        info = self.client.get(self.completion_path, headers=self.provider_headers).json()
        self.assertTrue(info["dispute_restricted"])
        self.assertFalse(info["resend_allowed"])
        self.assertFalse(info["verification_allowed"])
        self.assertEqual(self.client.post(f"{self.completion_path}/resend", headers=self.provider_headers).status_code, 409)
        self.assertEqual(self.verify_completion().status_code, 409)
        self.store.dispute_status = None
        self.assertEqual(self.verify_completion().status_code, 200)
        self.assertEqual(self.store.booking["status"], "completed")
        payment.assert_not_awaited()
        send.assert_awaited_once()

    def test_incorrect_attempts_persist_and_block_with_redacted_input(self):
        self.completion_setup()
        self.request_completion()
        for invalid in (42, "12345", "１２３４５６", "0000427", "123456 "):
            response = self.verify_completion(invalid)
            self.assertEqual(response.json(), {"detail": "Enter a six-digit completion code."})
        for attempt in range(1, 6):
            response = self.verify_completion("123456")
            self.assertEqual(response.status_code, 422 if attempt < 5 else 429)
            self.assertEqual(response.json()["detail"]["remaining_attempts"], 5 - attempt)
            row, = self.store.otps.values()
            self.assertEqual(row["wrong_attempt_count"], attempt)
            self.assertNotIn("123456", response.text)
            self.assertNotIn("123456", json.dumps(row["history"]))
        self.assertEqual(response.headers["Retry-After"], "300")
        self.store.clock += timedelta(seconds=1)
        blocked = self.verify_completion()
        self.assertEqual(blocked.headers["Retry-After"], "299")
        self.assertEqual(self.store.booking["status"], "awaiting_otp")

    def test_pending_failed_and_expired_codes_cannot_verify_but_unknown_can(self):
        _, send = self.completion_setup()
        send.side_effect = None
        send.return_value = EmailDeliveryResult("uncertain")
        self.assertEqual(self.request_completion().json()["otp"]["delivery_status"], "unknown")
        row, = self.store.otps.values()
        for state in ("pending", "failed"):
            row["delivery_status"] = state
            self.assertEqual(self.verify_completion().status_code, 409)
        row["delivery_status"] = "unknown"
        previous_time = self.store.clock
        self.store.clock = row["expires_at"]
        self.assertEqual(self.verify_completion().status_code, 409)
        self.store.clock = previous_time
        self.assertEqual(self.verify_completion().status_code, 200)

    def test_completion_and_verification_roll_back_when_an_operation_fails(self):
        _, send = self.completion_setup()
        self.store.fail_history = True
        self.assertEqual(self.request_completion().status_code, 500)
        self.assertEqual((self.store.booking["status"], self.store.otps), ("in_progress", {}))
        send.assert_not_awaited()

        self.store.fail_history = False
        self.assertEqual(self.request_completion().status_code, 200)
        execution = self.store.execution
        self.store.execution = None
        self.assertEqual(self.verify_completion("000043").status_code, 409)
        self.assertIsNone(self.store.execution)
        self.store.execution = execution
        self.store.fail_history = True
        self.assertEqual(self.verify_completion("000043").status_code, 500)
        row, = self.store.otps.values()
        self.assertEqual((row["status"], row["deleted_at"]), ("active", None))
        self.assertEqual([event["event"] for event in row["history"]], ["issued"])
        self.assertEqual(self.store.booking["status"], "awaiting_otp")
        self.assertIsNone(self.store.execution["completed_at"])
        self.assertEqual([entry["status"] for entry in self.store.history], ["awaiting_otp"])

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
        for status in ("on_the_way", "in_progress", "awaiting_otp", "completed"):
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
