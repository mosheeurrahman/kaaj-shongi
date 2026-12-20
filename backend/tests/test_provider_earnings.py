import os
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql+asyncpg://earnings:unused@localhost/unused",
    "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "GEOAPIFY_API_KEY": "unused",
    "JWT_SECRET_KEY": "earnings-test-key-only",
}):
    from app.core.dependencies import get_current_user
    from app.database import get_db
    from app.routes.provider_earnings_routes import router
    from app.schemas.provider_earnings_schema import EarningsFilters
    from app.services import provider_earnings_service as earnings


class ProviderEarningsRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.account = {"user_id": uuid4(), "role": "provider"}
        self.db = object()
        app.dependency_overrides[get_current_user] = lambda: self.account
        app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(app)
        self.base = "/api/provider/earnings"

    def test_query_filters_reach_chart_service_with_authenticated_provider(self):
        category_id = uuid4()
        with patch.object(earnings, "get_series", AsyncMock(return_value={
            "currency": "bdt", "period": "week", "items": [],
        })) as get_series:
            response = self.client.get(f"{self.base}/series", params={
                "start_date": "2024-01-01", "end_date": "2024-01-31",
                "category_id": str(category_id), "period": "week",
            })
        self.assertEqual(response.status_code, 200)
        db, provider_id, filters, period = get_series.await_args.args
        self.assertIs(db, self.db)
        self.assertEqual(provider_id, self.account["user_id"])
        self.assertEqual(filters.category_id, category_id)
        self.assertEqual(filters.start_date, date(2024, 1, 1))
        self.assertEqual(filters.end_date, date(2024, 1, 31))
        self.assertEqual(period, "week")

    def test_invalid_filters_and_customer_access_are_rejected(self):
        with patch.object(earnings, "get_summary", AsyncMock()) as get_summary:
            response = self.client.get(f"{self.base}/summary", params={
                "start_date": "2024-02-01", "end_date": "2024-01-31",
            })
            self.assertEqual(response.status_code, 422)
            self.account["role"] = "customer"
            self.assertEqual(self.client.get(f"{self.base}/summary").status_code, 403)
            get_summary.assert_not_awaited()

    def test_export_uses_same_filters_and_downloads_csv(self):
        category_id = uuid4()

        async def stream_csv(db, provider_id, filters):
            self.assertIs(db, self.db)
            self.assertEqual(provider_id, self.account["user_id"])
            self.assertEqual(filters.category_id, category_id)
            self.assertEqual(filters.end_date, date(2024, 1, 31))
            yield "booking_id,net_poisha\r\n"

        with patch.object(earnings, "stream_csv", stream_csv):
            response = self.client.get(f"{self.base}/export", params={
                "category_id": str(category_id), "end_date": "2024-01-31",
            })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/csv"))
        self.assertIn('filename="provider-earnings.csv"', response.headers["content-disposition"])
        self.assertEqual(response.text, "booking_id,net_poisha\r\n")


@unittest.skipUnless(os.getenv("EARNINGS_TEST_DATABASE_URL"), "requires a PostgreSQL test database")
class ProviderEarningsDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_counts_use_verified_completion_when_execution_is_missing(self):
        engine = create_async_engine(os.environ["EARNINGS_TEST_DATABASE_URL"])
        self.addAsyncCleanup(engine.dispose)
        provider_id, category_id, paid_id, unpaid_id = (uuid4() for _ in range(4))
        async with engine.begin() as connection:
            # Shadow the application tables with temporary fixtures for this query.
            for table, columns in {
                "bookings": "booking_id uuid, provider_id uuid, status text",
                "booking_items": "booking_id uuid, service_id uuid",
                "services": "service_id uuid, category_id uuid",
                "service_execution_records": "booking_id uuid, completed_at timestamptz",
                "booking_status_history": "booking_id uuid, status text, changed_at timestamptz",
                "otps": "booking_id uuid, type text, status text, verified_at timestamptz",
                "provider_earnings": (
                    "booking_id uuid, provider_id uuid, payment_id uuid, checkout_transaction_id uuid, currency text, "
                    "completed_at timestamptz, paid_at timestamptz, gross_poisha bigint, commission_poisha bigint, "
                    "commission_bps int, settlement_dispute_id uuid"
                ),
                "provider_earning_categories": (
                    "booking_id uuid, category_id uuid, gross_poisha bigint, commission_poisha bigint, refund_poisha bigint default 0"
                ),
                "provider_earning_refunds": "booking_id uuid, refund_transaction_id uuid, refunded_at timestamptz, deduction_poisha bigint",
                "payments": "id uuid, status text",
            }.items():
                await connection.execute(text(f"CREATE TEMP TABLE {table} ({columns}) ON COMMIT DROP"))

            params = {"provider": provider_id, "category": category_id, "paid": paid_id, "unpaid": unpaid_id}
            for statement in (
                "INSERT INTO payments VALUES (:paid, 'paid')",
                "INSERT INTO bookings VALUES (:paid, :provider, 'completed'), (:unpaid, :provider, 'completed')",
                "INSERT INTO otps VALUES (:unpaid, 'booking_completion', 'verified', '2024-01-07 17:45+00')",
                """INSERT INTO provider_earnings VALUES
                   (:paid, :provider, :paid, :paid, 'bdt', '2024-01-07 17:45+00', '2024-01-07 18:00+00', 100, 0, 0)""",
                "INSERT INTO provider_earning_categories VALUES (:paid, :category, 100, 0)",
                "INSERT INTO services VALUES (:unpaid, :category)",
                "INSERT INTO booking_items VALUES (:unpaid, :unpaid)",
            ):
                await connection.execute(text(statement), params)

            async with AsyncSession(bind=connection) as db:
                completion_day = date(2024, 1, 7)
                result = await earnings.get_summary(db, provider_id, EarningsFilters(
                    start_date=completion_day, end_date=completion_day, category_id=category_id,
                ))
                self.assertEqual(result["completed_jobs"], 2)
                self.assertEqual(result["filtered"]["paid_completed_jobs"], 0)
                self.assertEqual(result["lifetime"]["paid_completed_jobs"], 1)
