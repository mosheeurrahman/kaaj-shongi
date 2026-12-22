import logging
import os
import unittest
from collections import deque
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql+asyncpg://localhost/unused",
    "SUPABASE_URL": "https://example.invalid",
    "SUPABASE_SECRET_KEY": "unused",
    "GEOAPIFY_API_KEY": "unused",
    "JWT_SECRET_KEY": "local-test-only",
    "JWT_ALGORITHM": "HS256",
    "FRONTEND_URL": "http://testserver",
}):
    from app.core.dependencies import get_current_user
    from app.database import get_db, get_read_db
    from app.main import app as application
    from app.routes import auth_routes, customer_routes, location_routes, provider_profile_routes, search_routes
    from app.schemas.location_schema import Coordinates
    from app.services import auth_service, geocoding_service


PIN = dict(latitude=23.810321, longitude=90.412521, address="Flat 4, Dhaka")


class LocationTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        for module in (auth_routes, customer_routes, location_routes, provider_profile_routes, search_routes):
            app.include_router(module.router)
        self.db = MagicMock()
        self.db.execute = AsyncMock(return_value=MagicMock())
        self.db.commit = AsyncMock()
        self.db.rollback = AsyncMock()
        self.user = dict(user_id=uuid4(), role="customer")
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_read_db] = lambda: self.db
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.app = app

    def authorize(self):
        self.app.dependency_overrides[get_current_user] = lambda: self.user

    def test_area(self):
        for lat, lon in [(23.8, 90.4), (22.35, 91.83), (24.89, 91.87), (25.74, 89.25), (23, 90)]:
            Coordinates(latitude=lat, longitude=lon)
        for lat, lon in [(22.57, 88.36), (23.83, 91.28), (0, 0), (91, 90), (23, 181),
                         (float("nan"), 90), (23, float("inf")), (True, 90)]:
            with self.subTest(lat=lat, lon=lon), self.assertRaises(ValidationError):
                Coordinates(latitude=lat, longitude=lon)

    def test_signup_both_roles(self):
        data = dict(name="Member", email="member@example.org", password=uuid4().hex)
        for role in ("customer", "provider"):
            path = f"/api/auth/{role}/signup"
            for location in ({}, {"address": "Town"}, {**PIN, "address": " "}, {**PIN, "longitude": 0}):
                rejected = self.client.post(path, json={**data, **location})
                self.assertEqual(rejected.status_code, 422)
                self.assertNotIn(data["password"], rejected.text)
            self.db.execute.return_value.scalar_one_or_none.return_value = None
            with patch.object(auth_service, "run_password_task", AsyncMock(return_value="fixture")), \
                    patch.object(auth_service, "create_session", AsyncMock(return_value={
                        "access_token": "fixture", "refresh_token": "fixture"})):
                response = self.client.post(path, json={**data, **PIN})
            self.assertIn(response.status_code, [200, 201])
            sql, values = self.db.execute.call_args.args
            self.assertIn(f"INSERT INTO {role}s", str(sql))
            self.assertEqual({key: values[key] for key in PIN}, PIN)

    def test_search_requires_origin(self):
        for path in ("providers", "services/search"):
            for query in ("", "?latitude=23", "?latitude=23.83&longitude=91.28"):
                self.assertEqual(self.client.get("/api/marketplace/" + path + query).status_code, 422)
        self.db.execute.assert_not_awaited()

    def test_customer_profile_and_legacy(self):
        path = "/api/customers/me/profile"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.authorize()
        self.user["role"] = "provider"
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.put(path, json=dict(name="Member", **PIN)).status_code, 403)
        self.user["role"] = "customer"
        result = self.db.execute.return_value.mappings.return_value
        result.first.return_value = None
        self.assertIsNone(self.client.get("/api/location/me").json())
        record = dict(id=self.user["user_id"], name="Member", email="member@example.org", phone_no=None,
                      address="Old address", latitude=None, longitude=None, created_at=datetime.now(timezone.utc))
        result.one_or_none.return_value = record
        self.assertEqual(self.client.get(path).json()["address"], "Old address")
        self.assertEqual(self.client.put(path, json=dict(name="Member", email="other@example.org", **PIN)).status_code, 422)
        self.assertEqual(self.client.put(path, json=dict(name="Member", address="Only text")).status_code, 422)
        self.assertEqual(self.client.put(path, json=dict(name="Member")).status_code, 200)
        self.assertIsNone(self.db.execute.call_args.args[1]["latitude"])
        result.one_or_none.return_value = {**record, **PIN}
        response = self.client.put(path, json=dict(name="Member", **PIN))
        self.assertEqual(response.status_code, 200)
        values = self.db.execute.call_args.args[1]
        self.assertEqual(values["id"], self.user["user_id"])
        self.assertEqual({key: values[key] for key in PIN}, PIN)

    def test_provider_same_address_new_pin(self):
        self.authorize()
        data = dict(name="Owner", email="owner@example.org", **PIN)
        path = "/api/provider/profile/me"
        self.assertEqual(self.client.put(path, json=data).status_code, 403)
        self.user["role"] = "provider"
        result = self.db.execute.return_value.mappings.return_value
        result.one_or_none.return_value = dict(address=PIN["address"], email_taken=False)
        result.one.return_value = data
        self.assertEqual(self.client.put(path, json=data).status_code, 200)
        values = self.db.execute.call_args.args[1]
        self.assertEqual({key: values[key] for key in PIN}, PIN)
        self.db.commit.assert_awaited_once()

    def test_lookup_filter_and_reverse(self):
        with patch.object(geocoding_service, "_calls", deque()), patch("httpx.AsyncClient") as client:
            get = AsyncMock()
            client.return_value.__aenter__.return_value.get = get
            response = MagicMock()
            response.json.return_value = {"results": [
                dict(formatted="Road A", country_code="bd", lat=23.81, lon=90.41),
                dict(formatted="Road B", country_code="bd", lat=23.82, lon=90.42),
                dict(formatted="Outside", country_code="in", lat=22.57, lon=88.36),
            ]}
            get.return_value = response
            found = self.client.post("/api/location/search", json={"query": "Road"}).json()
            self.assertEqual([item["address"] for item in found], ["Road A", "Road B"])
            self.assertEqual(get.call_args.kwargs["params"]["filter"], "countrycode:bd")
            reverse = self.client.post("/api/location/reverse", json=PIN)
            self.assertEqual(reverse.json()["address"], "Road A")
            self.assertEqual(get.call_args.kwargs["params"]["lat"], PIN["latitude"])

    def test_lookup_limit(self):
        with patch.object(geocoding_service, "_calls", deque()), patch.object(geocoding_service, "monotonic", return_value=1):
            for _ in range(5):
                geocoding_service.limit_lookups("test")
            with self.assertRaises(HTTPException) as raised:
                geocoding_service.limit_lookups("test")
            self.assertEqual(raised.exception.status_code, 429)

    def test_geocoder_url_never_appears_in_httpx_logs(self):
        logger = logging.getLogger("httpx")
        with self.assertLogs(logger, level="INFO") as logs:
            logger.info("HTTP Request: GET %s", httpx.URL("https://api.geoapify.com/v1/geocode/search?text=private"))
            logger.info("HTTP Request: GET %s", httpx.URL("https://example.org/"))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("example.org", logs.output[0])

    def test_marketplace_access_logs_omit_customer_coordinates(self):
        logger = logging.getLogger("uvicorn.access")
        with self.assertLogs(logger, level="INFO") as logs:
            for endpoint in ("providers", "services/search"):
                path = "/api/marketplace/" + endpoint
                self.assertIn(path, application.openapi()["paths"])
                logger.info('%s - "%s %s HTTP/%s" %d', "client", "GET", path + "?latitude=23&longitude=90", "1.1", 200)
        self.assertEqual(len(logs.output), 2)
        for entry in logs.output:
            self.assertIn("GET /api/marketplace/", entry)
            self.assertNotIn("?", entry)
