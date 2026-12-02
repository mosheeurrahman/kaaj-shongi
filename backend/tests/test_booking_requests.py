import asyncio
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

# Import the app with a synthetic URL. Database tests supply a separate engine.
with patch.dict(os.environ, {"DATABASE_URL": "postgresql+asyncpg://localhost/unused"}):
    from app.controllers import booking_request_controller as controller
    from app.main import app
    from app.routes.booking_request_routes import require_booking_account
    from app.schemas.booking_request_schema import BookingAccount

pytestmark = pytest.mark.asyncio
PREFIX = "/api/bookings"
MIGRATION = (
    Path(__file__).resolve().parents[2] / "database/migrations/001_module01.sql"
)


@pytest_asyncio.fixture
async def database(monkeypatch):
    database_url = os.getenv("BOOKING_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set BOOKING_TEST_DATABASE_URL to a dedicated local PostgreSQL database.")
    url = make_url(database_url)
    if (
        url.drivername != "postgresql+asyncpg"
        or url.host not in ("localhost", "127.0.0.1", "::1")
        or set(url.query) - {"ssl"}
        or not (url.database or "").startswith("kaajshongi_test")
    ):
        pytest.fail("Booking tests require a local postgresql+asyncpg test database.")

    schema = f"booking_test_{uuid4().hex}"
    admin_engine = create_async_engine(url, poolclass=NullPool)
    test_engine = create_async_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "server_settings": {
                "search_path": f"{schema},pg_catalog",
                "application_name": schema,
            }
        },
    )
    try:
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        async with test_engine.connect() as connection:
            raw = await connection.get_raw_connection()
            await raw.driver_connection.execute(MIGRATION.read_text(encoding="utf-8"))
        async with test_engine.begin() as connection:
            fixtures = [
                """
                INSERT INTO customers (id, name, email, password_hash) VALUES
                (1, 'Customer One', 'customer@example.test', 'fixture'),
                (2, 'Customer Two', 'other-customer@example.test', 'fixture')
                """,
                """
                INSERT INTO providers (id, name, email, password_hash) VALUES
                (1, 'Provider One', 'provider@example.test', 'fixture'),
                (2, 'Provider Two', 'other-provider@example.test', 'fixture')
                """,
                "INSERT INTO categories (id, name) VALUES (1, 'Repairs')",
                """
                INSERT INTO services (service_id, provider_id, category_id, service_name, price)
                VALUES (1, 1, 1, 'Inspection', 999), (2, 1, 1, 'Repair', 999)
                """,
            ]
            for statement in fixtures:
                await connection.execute(text(statement))
        monkeypatch.setattr(controller, "engine", test_engine)
        yield test_engine, schema
    finally:
        await test_engine.dispose()
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin_engine.dispose()


@pytest_asyncio.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as test_client:
        yield test_client


@pytest.fixture
def authenticate(monkeypatch):
    def set_account(account_type="provider", account_id=1):
        async def override():
            return BookingAccount(account_type=account_type, account_id=account_id)

        monkeypatch.setitem(app.dependency_overrides, require_booking_account, override)

    return set_account


async def add_booking(
    database,
    *,
    status="pending",
    customer_id=1,
    provider_id=1,
    hours=4,
    appointment_at=None,
    with_items=False,
):
    engine, _ = database
    async with engine.begin() as connection:
        if appointment_at is None:
            appointment_at = await connection.scalar(text("SELECT clock_timestamp()"))
            appointment_at += timedelta(hours=hours)
        booking_id = await connection.scalar(
            text("""
                INSERT INTO bookings (
                    customer_id, provider_id, appointment_at, service_address,
                    platform_fee, tax_amount, status, created_at
                )
                VALUES (:customer, :provider, :appointment, 'Test Street', 2, 3,
                        :status, '2026-01-01T00:00:00Z')
                RETURNING booking_id
            """),
            {
                "customer": customer_id,
                "provider": provider_id,
                "appointment": appointment_at,
                "status": status,
            },
        )
        if with_items:
            await connection.execute(
                text("""
                    INSERT INTO booking_items
                        (booking_id, service_id, agreed_price, problem_description,
                         attachment_paths)
                    VALUES (:id, 1, 10.50, 'Inspect the fixture', ARRAY['photo.jpg']),
                           (:id, 2, 14.50, 'Repair the fixture', ARRAY[]::TEXT[])
                """),
                {"id": booking_id},
            )
        return booking_id


async def booking_state(database, booking_id):
    engine, _ = database
    async with engine.connect() as connection:
        result = await connection.execute(
            text("""
                SELECT b.status, h.status, h.changed_by_customer, h.reason
                FROM bookings AS b
                LEFT JOIN booking_status_history AS h ON h.booking_id = b.booking_id
                WHERE b.booking_id = :booking_id
                ORDER BY h.id
            """),
            {"booking_id": booking_id},
        )
        return [tuple(row) for row in result]


async def test_provider_lists_assigned_bookings(client, database, authenticate):
    authenticate()
    first = await add_booking(database)
    second = await add_booking(database, with_items=True)
    await add_booking(database, provider_id=2)

    response = await client.get(f"{PREFIX}/requests", params={"limit": 1})
    assert response.status_code == 200
    data = response.json()
    assert (data["page"], data["limit"], data["total"], data["total_pages"]) == (1, 1, 2, 2)
    booking, = data["bookings"]
    assert booking["booking_id"] == second
    assert booking["customer_name"] == "Customer One"
    assert booking["service_count"] == 2
    assert booking["subtotal"] == "25.00"
    assert booking["final_total"] == "30.00"

    second_page = await client.get(f"{PREFIX}/requests", params={"limit": 1, "page": 2})
    assert second_page.json()["bookings"][0]["booking_id"] == first
    empty_page = await client.get(f"{PREFIX}/requests", params={"limit": 1, "page": 3})
    assert empty_page.json()["bookings"] == []
    assert empty_page.json()["total"] == 2


@pytest.mark.parametrize("status", ["pending", "accepted", "declined", "cancelled"])
async def test_provider_filters_bookings(client, database, authenticate, status):
    authenticate()
    booking_id = await add_booking(database, status=status)
    await add_booking(database, status=status, provider_id=2)
    await add_booking(database, status="pending" if status != "pending" else "accepted")

    response = await client.get(f"{PREFIX}/requests", params={"status": status})
    assert response.status_code == 200
    assert [row["booking_id"] for row in response.json()["bookings"]] == [booking_id]
    assert response.json()["total"] == 1


@pytest.mark.parametrize("account_type", ["provider", "customer"])
async def test_booking_details(client, database, authenticate, account_type):
    authenticate(account_type)
    booking_id = await add_booking(database, with_items=True)

    response = await client.get(f"{PREFIX}/{booking_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["customer"]["name"] == "Customer One"
    assert data["provider"]["name"] == "Provider One"
    assert [item["service_name"] for item in data["services"]] == ["Inspection", "Repair"]
    assert data["services"][0]["attachment_paths"] == ["photo.jpg"]
    assert data["services"][0]["problem_description"] == "Inspect the fixture"
    assert data["subtotal"] == "25.00"
    assert data["final_total"] == "30.00"
    assert "password_hash" not in response.text
    assert "refresh_token" not in response.text


async def test_accept_updates_booking_and_history_once(client, database, authenticate):
    authenticate()
    booking_id = await add_booking(database)
    path = f"{PREFIX}/{booking_id}/accept"

    response = await client.patch(path)
    assert response.status_code == 200
    assert response.json() == {"booking_id": booking_id, "status": "accepted"}
    assert (await client.patch(path)).status_code == 409
    assert await booking_state(database, booking_id) == [("accepted", "accepted", False, None)]


async def test_decline_updates_booking_and_history(client, database, authenticate):
    authenticate()
    booking_id = await add_booking(database)
    path = f"{PREFIX}/{booking_id}/decline"

    response = await client.patch(path, json={"reason": "  Unavailable  "})
    assert response.status_code == 200
    assert response.json() == {
        "booking_id": booking_id, "status": "declined", "reason": "Unavailable"
    }
    assert (await client.patch(path, json={"reason": "Unavailable"})).status_code == 409
    assert await booking_state(database, booking_id) == [
        ("declined", "declined", False, "Unavailable")
    ]


@pytest.mark.parametrize("action", ["decline", "cancel"])
@pytest.mark.parametrize("body", [None, {}, {"reason": " \t\n"}, {"reason": "contains\x00null"}])
async def test_reason_validation(client, authenticate, action, body):
    authenticate()
    response = await client.patch(f"{PREFIX}/1/{action}", json=body)
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("account_type", "initial_status"), [("customer", "pending"), ("provider", "accepted")]
)
async def test_cancel_eligible_booking(client, database, authenticate, account_type, initial_status):
    authenticate(account_type)
    booking_id = await add_booking(database, status=initial_status)
    path = f"{PREFIX}/{booking_id}/cancel"

    response = await client.patch(path, json={"reason": "Appointment no longer needed"})
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert (await client.patch(path, json={"reason": "Again"})).status_code == 409
    assert await booking_state(database, booking_id) == [
        ("cancelled", "cancelled", account_type == "customer", "Appointment no longer needed")
    ]


@pytest.mark.parametrize(("hours", "expected"), [(1, 409), (2, 200), (-1, 409)])
async def test_cancellation_cutoff(client, database, authenticate, monkeypatch, hours, expected):
    authenticate("customer")
    engine, _ = database
    async with engine.connect() as connection:
        now = await connection.scalar(text("SELECT clock_timestamp()"))

    async def fixed_database_time(connection):
        return now

    monkeypatch.setattr(controller, "database_now", fixed_database_time)
    booking_id = await add_booking(database, appointment_at=now + timedelta(hours=hours))

    response = await client.patch(f"{PREFIX}/{booking_id}/cancel", json={"reason": "Unavailable"})
    assert response.status_code == expected
    if expected == 409:
        assert await booking_state(database, booking_id) == [("pending", None, None, None)]


@pytest.mark.parametrize(
    ("action", "status", "hours"),
    [
        ("cancel", "declined", 4),
        ("cancel", "cancelled", 4),
        ("decline", "accepted", 4),
        ("accept", "accepted", 4),
        ("accept", "pending", -1),
    ],
)
async def test_invalid_transitions_leave_no_history(
    client, database, authenticate, action, status, hours
):
    authenticate()
    booking_id = await add_booking(database, status=status, hours=hours)
    body = None if action == "accept" else {"reason": "Unavailable"}

    response = await client.patch(f"{PREFIX}/{booking_id}/{action}", json=body)
    assert response.status_code == 409
    assert await booking_state(database, booking_id) == [(status, None, None, None)]


async def test_conflicting_appointment(client, database, authenticate):
    authenticate()
    engine, _ = database
    async with engine.connect() as connection:
        appointment_at = await connection.scalar(text("SELECT now() + interval '6 hours'"))
    await add_booking(database, status="accepted", appointment_at=appointment_at)
    booking_id = await add_booking(database, appointment_at=appointment_at)

    assert (await client.patch(f"{PREFIX}/{booking_id}/accept")).status_code == 409
    assert await booking_state(database, booking_id) == [("pending", None, None, None)]


async def test_concurrent_acceptance(client, database, authenticate):
    authenticate()
    engine, schema = database
    async with engine.connect() as connection:
        appointment_at = await connection.scalar(text("SELECT now() + interval '6 hours'"))
    ids = [await add_booking(database, appointment_at=appointment_at) for _ in range(2)]

    # Make both API requests wait on the same provider row before releasing it.
    tasks = []
    try:
        async with engine.begin() as gate, engine.connect() as observer:
            await gate.execute(text("SELECT id FROM providers WHERE id = 1 FOR UPDATE"))
            tasks = [
                asyncio.create_task(client.patch(f"{PREFIX}/{booking_id}/accept"))
                for booking_id in ids
            ]
            async with asyncio.timeout(10):
                while True:
                    # PostgreSQL caches activity snapshots for the transaction.
                    await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                    waiting = await observer.scalar(
                        text("""
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE application_name = :schema
                              AND wait_event_type = 'Lock'
                              AND query LIKE 'SELECT id FROM providers%'
                        """),
                        {"schema": schema},
                    )
                    if waiting == 2:
                        break
                    await asyncio.sleep(0.02)
        responses = await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    assert sorted(response.status_code for response in responses) == [200, 409]
    for booking_id, response in zip(ids, responses, strict=True):
        expected = (
            ("accepted", "accepted", False, None)
            if response.status_code == 200 else ("pending", None, None, None)
        )
        assert await booking_state(database, booking_id) == [expected]


async def test_history_returns_only_stored_records_in_order(client, database, authenticate):
    authenticate("customer")
    booking_id = await add_booking(database, status="cancelled")
    response = await client.get(f"{PREFIX}/{booking_id}/history")
    assert response.status_code == 200
    assert response.json() == {"booking_id": booking_id, "status": "cancelled", "history": []}

    engine, _ = database
    async with engine.begin() as connection:
        await connection.execute(
            text("""
                INSERT INTO booking_status_history
                    (booking_id, status, changed_by_customer, changed_at, reason)
                VALUES (:id, 'accepted', FALSE, '2026-01-02T00:00:00Z', NULL),
                       (:id, 'pending', TRUE, '2026-01-01T00:00:00Z', NULL),
                       (:id, 'cancelled', TRUE, '2026-01-02T00:00:00Z', 'Unavailable')
            """),
            {"id": booking_id},
        )
    data = (await client.get(f"{PREFIX}/{booking_id}/history")).json()
    assert [(row["id"], row["status"], row["changed_by"], row["reason"]) for row in data["history"]] == [
        (2, "pending", "customer", None),
        (1, "accepted", "provider", None),
        (3, "cancelled", "customer", "Unavailable"),
    ]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/requests"), ("GET", "/1"), ("GET", "/1/history"),
        ("GET", "/summary"), ("GET", "/my-bookings"),
        ("GET", "/1/cancellation-eligibility"),
        ("PATCH", "/1/accept"), ("PATCH", "/1/decline"), ("PATCH", "/1/cancel"),
    ],
)
async def test_unauthenticated_requests_are_denied(client, method, path):
    assert (await client.request(method, PREFIX + path)).status_code == 401


@pytest.mark.parametrize("account_type", ["provider", "customer", "admin"])
async def test_other_roles_or_owners_cannot_access_booking(
    client, database, authenticate, account_type
):
    authenticate(account_type)
    # ID 1 exists in both account tables. The other role's ID grants no access.
    booking_id = await add_booking(
        database,
        customer_id=2 if account_type == "customer" else 1,
        provider_id=2 if account_type == "provider" else 1,
    )
    path = f"{PREFIX}/{booking_id}"
    assert (await client.get(path)).status_code == 403
    assert (await client.get(f"{path}/history")).status_code == 403
    assert (await client.get(f"{path}/cancellation-eligibility")).status_code == 403
    assert (await client.patch(f"{path}/cancel", json={"reason": "Denied"})).status_code == 403
    assert (await client.patch(f"{path}/accept")).status_code == 403
    assert (await client.patch(f"{path}/decline", json={"reason": "Denied"})).status_code == 403
    assert await booking_state(database, booking_id) == [("pending", None, None, None)]


@pytest.mark.parametrize("account_type", ["customer", "admin"])
async def test_only_providers_list_requests(client, authenticate, account_type):
    authenticate(account_type)
    assert (await client.get(f"{PREFIX}/requests")).status_code == 403


async def test_nonexistent_booking(client, database, authenticate):
    authenticate()
    assert (await client.get(f"{PREFIX}/1")).status_code == 404
    assert (await client.get(f"{PREFIX}/1/history")).status_code == 404
    assert (await client.get(f"{PREFIX}/1/cancellation-eligibility")).status_code == 404
    assert (await client.patch(f"{PREFIX}/1/accept")).status_code == 404


async def test_failed_history_insert_rolls_back_update(client, database, authenticate):
    authenticate()
    engine, _ = database
    booking_id = await add_booking(database)

    def reject_history_insert(connection, cursor, statement, parameters, context, executemany):
        if "INSERT INTO booking_status_history" in statement:
            raise SQLAlchemyError("Private database error")

    event.listen(engine.sync_engine, "before_cursor_execute", reject_history_insert)
    try:
        response = await client.patch(f"{PREFIX}/{booking_id}/accept")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", reject_history_insert)

    assert response.status_code == 500
    assert response.json() == {"detail": "Unable to complete the booking operation."}
    assert await booking_state(database, booking_id) == [("pending", None, None, None)]


@pytest.mark.parametrize("params", [{"status": "invalid"}, {"page": 0}, {"limit": 101}])
async def test_list_parameter_validation(client, authenticate, params):
    authenticate()
    assert (await client.get(f"{PREFIX}/requests", params=params)).status_code == 422


async def test_connection_failure_returns_generic_json(client, authenticate):
    authenticate()
    with patch.object(type(controller.engine), "begin", side_effect=OSError("Private endpoint")):
        response = await client.get(f"{PREFIX}/requests")

    assert response.status_code == 500
    assert response.json() == {"detail": "Unable to complete the booking operation."}


async def test_swagger_documents_booking_routes(client):
    assert (await client.get("/docs")).status_code == 200
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/api/health" in paths
    expected = {
        "/requests": "get", "/{booking_id}": "get", "/{booking_id}/history": "get",
        "/summary": "get", "/my-bookings": "get",
        "/{booking_id}/cancellation-eligibility": "get",
        "/{booking_id}/accept": "patch", "/{booking_id}/decline": "patch",
        "/{booking_id}/cancel": "patch",
    }
    assert {path for path in paths if path.startswith(PREFIX)} == {
        PREFIX + path for path in expected
    }
    for path, method in expected.items():
        operation = paths[PREFIX + path][method]
        assert operation["tags"] == ["Booking Request & Cancellation Management"]
        assert operation["summary"] and operation["description"]
        assert {"200", "401", "403", "500"} <= operation["responses"].keys()
        if path != "/summary":
            assert "422" in operation["responses"]
        if path.startswith("/{booking_id}"):
            assert operation["parameters"][0]["description"]
        if path.endswith(("/decline", "/cancel")):
            assert operation["requestBody"]["required"] is True


async def test_provider_summary_counts_only_assigned_bookings(client, database, authenticate):
    authenticate("provider", 2)
    empty = await client.get(f"{PREFIX}/summary")
    assert empty.status_code == 200
    assert empty.json() == dict(total=0, pending=0, accepted=0, declined=0, cancelled=0)

    authenticate()
    for status in ("pending", "pending", "accepted", "declined", "cancelled"):
        await add_booking(database, status=status)
    await add_booking(database, status="accepted", provider_id=2)

    response = await client.get(f"{PREFIX}/summary")
    assert response.status_code == 200
    assert response.json() == dict(total=5, pending=2, accepted=1, declined=1, cancelled=1)


async def test_customer_bookings_are_scoped_paginated_and_unique(client, database, authenticate):
    authenticate("customer")
    first = await add_booking(database, status="accepted", provider_id=2)
    second = await add_booking(database, with_items=True)
    await add_booking(database, customer_id=2)

    response = await client.get(f"{PREFIX}/my-bookings", params={"limit": 1})
    assert response.status_code == 200
    data = response.json()
    assert (data["page"], data["limit"], data["total"], data["total_pages"]) == (1, 1, 2, 2)
    booking, = data["bookings"]
    assert booking["booking_id"] == second
    assert booking["provider_id"] == 1 and booking["provider_name"] == "Provider One"
    assert booking["services"] == [
        {"service_id": 1, "service_name": "Inspection", "agreed_price": "10.50"},
        {"service_id": 2, "service_name": "Repair", "agreed_price": "14.50"},
    ]
    assert booking["subtotal"] == "25.00" and booking["final_total"] == "30.00"

    response = await client.get(f"{PREFIX}/my-bookings", params={"status": "accepted"})
    assert response.status_code == 200
    result, = response.json()["bookings"]
    assert result["booking_id"] == first and result["provider_name"] == "Provider Two"
    assert result["services"] == [] and result["subtotal"] == "0.00"

    assert (await client.get(f"{PREFIX}/my-bookings", params={"status": "declined"})).json() == {
        "bookings": [], "page": 1, "limit": 10, "total": 0, "total_pages": 0
    }


@pytest.mark.parametrize(
    ("account_type", "status", "minutes", "eligible"),
    [
        ("provider", "pending", 180, True),
        ("customer", "accepted", 120, True),
        ("customer", "accepted", 119, False),
        ("provider", "pending", -1, False),
        ("customer", "declined", 180, False),
        ("provider", "cancelled", 180, False),
    ],
)
async def test_cancellation_eligibility_matches_policy_without_writing(
    client, database, authenticate, monkeypatch, account_type, status, minutes, eligible
):
    authenticate(account_type)
    engine, _ = database
    async with engine.connect() as connection:
        now = await connection.scalar(text("SELECT clock_timestamp()"))

    async def fixed_database_time(connection):
        return now

    monkeypatch.setattr(controller, "database_now", fixed_database_time)
    appointment = now + timedelta(minutes=minutes)
    booking_id = await add_booking(database, status=status, appointment_at=appointment)
    path = f"{PREFIX}/{booking_id}"
    response = await client.get(f"{path}/cancellation-eligibility")
    assert response.status_code == 200
    data = response.json()
    assert data == {
        "booking_id": booking_id,
        "status": status,
        "appointment_at": appointment.isoformat().replace("+00:00", "Z"),
        "can_cancel": eligible,
        "minutes_remaining": minutes,
        "minimum_notice_minutes": 120,
        "reason": controller.cancellation_restriction(status, timedelta(minutes=minutes)),
    }
    assert (data["reason"] is None) == eligible
    assert await booking_state(database, booking_id) == [(status, None, None, None)]

    response = await client.patch(f"{path}/cancel", json={"reason": "Schedule changed"})
    assert response.status_code == (200 if eligible else 409)
    if not eligible:
        assert response.json()["detail"] == data["reason"]


@pytest.mark.parametrize(
    ("account_type", "path"),
    [("customer", "/summary"), ("provider", "/my-bookings"), ("admin", "/my-bookings")],
)
async def test_new_list_routes_enforce_account_role(client, authenticate, account_type, path):
    authenticate(account_type)
    assert (await client.get(PREFIX + path)).status_code == 403


async def test_customer_bookings_validate_filters(client, authenticate):
    authenticate("customer")
    for params in ({"status": "invalid"}, {"page": 0}, {"limit": 101}):
        assert (await client.get(f"{PREFIX}/my-bookings", params=params)).status_code == 422


async def test_standard_startup_requires_authenticated_account():
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1354"
    ) as client:
        assert require_booking_account not in app.dependency_overrides
        response = await client.get(
            f"{PREFIX}/summary",
            headers={"Authorization": "Bearer invalid", "X-User-ID": "2", "X-User-Role": "provider"},
        )
        assert response.status_code == 401
        assert response.json() == {"detail": "Authentication is required."}
