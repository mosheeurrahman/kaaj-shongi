"""Use the same migrated disposable database as settlement tests, rolling back ranking fixtures."""
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.controllers.search_controller import get_provider_profile
from app.schemas.search_schema import ProviderListResponse, ServiceSearchResponse, ProviderProfileResponse
from app.schemas.service_schema import ServiceCreate, ServiceUpdate
from app.services import assistant_recommendation_service as assistant, marketplace_service as marketplace
from app.services import auth_service, service_catalog


URL = os.getenv("SETTLEMENT_TEST_DATABASE_URL")


class MarketplaceTests(unittest.IsolatedAsyncioTestCase):
    def isolated_engine(self):
        url = make_url(URL)
        self.assertEqual(url.database, "kaaj_test")
        self.assertFalse(url.host)
        self.assertTrue(url.query["host"].startswith("/tmp/"))
        engine = create_async_engine(url, hide_parameters=True)
        self.addAsyncCleanup(engine.dispose)
        return engine

    @unittest.skipUnless(URL, "requires isolated PostgreSQL")
    async def test_provider_registration_and_scoped_catalog_edits(self):
        engine = self.isolated_engine()
        async with engine.connect() as connection, connection.begin():
            # Service commits release savepoints. Roll back the outer fixture transaction at the end.
            async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint") as db:
                email = uuid4().hex + "@example.org"
                with patch.object(auth_service, "run_password_task", return_value="fixture"):
                    await auth_service.register_account(db, "provider", "Owner", email, uuid4().hex,
                                                        None, "Dhaka", 23.81, 90.41, "Plumbing")
                row = (await db.execute(text("SELECT id, bio FROM providers WHERE email=:email"),
                                        {"email": email})).one()
                self.assertEqual(row.bio, "Plumbing")
                owner = dict(role="provider", user_id=row.id)
                category = await db.scalar(text("INSERT INTO categories(name) VALUES (:name) RETURNING id"),
                                           {"name": uuid4().hex})
                data = ServiceCreate(category_id=category, service_name="Pipe repair", price="123.45")
                service = await service_catalog.create_service(data, owner, db)
                sid = service["service_id"]
                change = ServiceUpdate(description="Repair leaks")
                with self.assertRaises(HTTPException) as denied:
                    await service_catalog.update_service(sid, change, dict(role="provider", user_id=uuid4()), db)
                self.assertEqual(denied.exception.status_code, 404)
                updated = await service_catalog.update_service(sid, change, owner, db)
                self.assertEqual(updated["price"], data.price)
                self.assertEqual(updated["description"], change.description)
                await service_catalog.delete_service(sid, owner, db)
                with self.assertRaises(HTTPException) as missing:
                    await service_catalog.require_owned_service(db, sid, row.id, active_only=True)
                self.assertEqual(missing.exception.status_code, 404)
            await connection.rollback()

    async def test_nearest_requires_coordinates(self):
        with self.assertRaises(HTTPException):
            await marketplace.search(None, providers=True, sort="nearest")

    @unittest.skipUnless(URL, "requires isolated PostgreSQL")
    async def test_rank_before_pagination_and_respect_radius_and_explicit_sort(self):
        engine = self.isolated_engine()

        async with AsyncSession(engine) as db:
            category = await db.scalar(text("INSERT INTO categories(name) VALUES (:name) RETURNING id"),
                                       {"name": uuid4().hex})
            admin = await db.scalar(text("""INSERT INTO admins(name,email,password_hash)
                VALUES ('Admin',:email,'fixture') RETURNING id"""), {"email": uuid4().hex+"@example.org"})
            customer = await db.scalar(text("""INSERT INTO customers(name,email,password_hash,latitude,longitude)
                VALUES ('Customer',:email,'fixture',23,90) RETURNING id"""), {"email": uuid4().hex+"@example.org"})
            origin = dict(latitude=23, longitude=90, radius_km=10)
            ids = {}
            for name, lat, price, paid in [
                ("Nearby", 23.001, 200, False), ("Cheapest", 23.01, 20, False),
                ("Verified", 23.03, 500, True), ("Distant", 24, 1, True), ("Unknown", None, 2, True),
            ]:
                provider = await db.scalar(text("""INSERT INTO providers(name,email,password_hash,latitude,longitude)
                    VALUES (:name,:email,'fixture',:lat,:lon) RETURNING id"""),
                    {"name": name, "email": uuid4().hex+"@example.org", "lat": lat, "lon": 90 if lat else None})
                ids[name] = await db.scalar(text("""INSERT INTO services(service_name,category_id,provider_id,price)
                    VALUES ('Kitchen Plumbing',:category,:provider,:price) RETURNING service_id"""),
                    {"category": category, "provider": provider, "price": price})
                if name == "Cheapest":
                    booking = await db.scalar(text("""INSERT INTO bookings(customer_id,provider_id,status,
                        appointment_date,slot_numbers,service_address) VALUES (:customer,:provider,'completed',
                        '2026-01-04','{1}','Fixture') RETURNING booking_id"""), {"customer": customer, "provider": provider})
                    await db.execute(text("""INSERT INTO reviews(booking_id,customer_id,provider_id,rating,comment)
                        VALUES (:booking,:customer,:provider,5,'Excellent')"""),
                        {"booking": booking, "customer": customer, "provider": provider})
                if paid:
                    verification = await db.scalar(text("""INSERT INTO provider_verifications(provider_id,status,
                        identity_path,certificate_path,eligibility,submitted_at,reviewed_at,reviewed_by)
                        VALUES (:provider,'approved','id','cert','{}',now(),now(),:admin) RETURNING id"""),
                        {"provider": provider, "admin": admin})
                    token = uuid4().hex
                    await db.execute(text("""INSERT INTO stripe_webhook_events(stripe_event_id,event_type)
                        VALUES (:event,'checkout.session.completed')"""), {"event": "evt_"+token})
                    await db.execute(text("""INSERT INTO provider_subscriptions(provider_id,verification_id,
                        status,stripe_checkout_session_id,stripe_payment_intent_id,stripe_event_id,paid_at,valid_from,valid_until)
                        VALUES (:provider,:verification,'paid',:session,:intent,:event,now(),now(),now()+interval '720 hours')"""),
                        {"provider": provider, "verification": verification, "session": "cs_test_"+token,
                         "intent": "pi_"+token, "event": "evt_"+token})

            page = await marketplace.search(db, providers=True, category_id=category)
            self.assertEqual(page["count"], 5)
            self.assertEqual(page["providers"][0]["service_names"], ["Kitchen Plumbing"])
            verified = next(row for row in page["providers"] if row["name"] == "Verified")

            async def public_status():
                result = await get_provider_profile(Mock(), db, verified["id"])
                profile = ProviderProfileResponse.model_validate(result)
                self.assertNotIn("identity_path", result)
                return profile.is_verified

            self.assertTrue(await public_status())
            filters = dict(category_id=category, latitude=23, longitude=90, radius_km=5)
            for providers in (True, False):
                async def names(**options):
                    result = await marketplace.search(db, providers=providers, **filters, **options)
                    if providers:
                        return [r.name for r in ProviderListResponse.model_validate(result).providers]
                    return [r.provider_name for r in ServiceSearchResponse.model_validate(result).services]

                self.assertEqual(await names(), ["Verified", "Cheapest", "Nearby"])
                self.assertEqual(await names(limit=1), ["Verified"])
                self.assertEqual(await names(offset=1, limit=1), ["Cheapest"])
                self.assertEqual(await names(sort="nearest", limit=1), ["Nearby"])
                self.assertEqual(await names(sort="lowest_price", limit=1), ["Cheapest"])
                self.assertEqual(await names(max_price=100), ["Cheapest"])
                self.assertEqual(await names(min_rating=4.5, limit=1), ["Cheapest"])

            matches = await assistant.find_service_matches(db, origin, category, ["kitchen plumbing"])
            self.assertEqual([row["service_id"] for row in matches],
                             [ids["Verified"], ids["Cheapest"], ids["Nearby"]])
            matches = await assistant.find_fallback_matches(db, origin, category, "kitchen plumbing")
            self.assertEqual(matches[0]["service_id"], ids["Verified"])

            moved = dict(origin, latitude=24)
            matches = await assistant.find_service_matches(db, moved, category, ["kitchen plumbing"])
            self.assertEqual([row["service_id"] for row in matches], [ids["Distant"]])
            shifted = await marketplace.search(db, providers=True, category_id=category, **moved)
            self.assertEqual([row["name"] for row in shifted["providers"]], ["Distant"])

            await db.execute(text("""UPDATE provider_verifications SET status='revoked',revoked_by=:admin,
                revoked_at=clock_timestamp(),reason='fixture' WHERE provider_id=:id"""),
                {"admin": admin, "id": verified["id"]})
            self.assertFalse(await public_status())
            result = await marketplace.search(db, providers=True, limit=1, **filters)
            self.assertEqual(result["providers"][0]["name"], "Cheapest")

            await db.execute(text("UPDATE providers SET profile_pic_path=:path WHERE id=:id"),
                             {"path": "profile.png", "id": verified["id"]})
            storage = Mock()
            url = "https://example.org/profile.png"
            storage.storage.from_.return_value.get_public_url = AsyncMock(return_value=url)
            result = await marketplace.search(db, providers=True, supabase=storage, **filters)
            profiles = ProviderListResponse.model_validate(result).providers
            photo = next(item for item in profiles if item.name == "Verified")
            self.assertEqual(photo.profile_pic_path, "profile.png")
            self.assertEqual(photo.profile_pic_url, url)
