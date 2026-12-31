from collections import deque
from time import monotonic

import httpx
from fastapi import HTTPException

from app.config import settings
from app.schemas.location_schema import Coordinates, LocationUpdateRequest

DAILY_LIMIT = 3000
REQUESTS_PER_SECOND = 5
CLIENT_REQUESTS_PER_MINUTE = 30
_calls = deque()


def limit_lookups(client: str):
    # One process shares the free quota across search and reverse lookups.
    now = monotonic()
    while _calls and _calls[0][0] <= now - 86400:
        _calls.popleft()
    if len(_calls) >= DAILY_LIMIT:
        raise HTTPException(429, "Daily address lookup limit reached. Please try later.")
    if len(_calls) >= REQUESTS_PER_SECOND and _calls[-REQUESTS_PER_SECOND][0] > now - 1:
        raise HTTPException(429, "Address lookup is busy. Please retry in a moment.")
    recent = 0
    for timestamp, host in reversed(_calls):
        if timestamp <= now - 60:
            break
        recent += host == client
    if recent >= CLIENT_REQUESTS_PER_MINUTE:
        raise HTTPException(429, "Too many address lookups. Please wait a minute.")
    _calls.append((now, client))


async def _lookup(operation, **params):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"https://api.geoapify.com/v1/geocode/{operation}",
                params={**params, "format": "json", "apiKey": settings.geoapify_api_key.get_secret_value()},
            )
            response.raise_for_status()
            results = response.json()["results"]
            if not isinstance(results, list):
                raise ValueError
            return [row for row in results if isinstance(row, dict) and row.get("country_code") == "bd"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Address lookup unavailable. Please try again.") from None


async def search_addresses(query: str):
    rows = await _lookup("search", text=query, filter="countrycode:bd", limit=6)
    results = []
    for row in rows:
        try:
            point = LocationUpdateRequest(address=row["formatted"], latitude=row["lat"], longitude=row["lon"])
        except (KeyError, ValueError):
            continue
        if point not in results:
            results.append(point)
    return results


async def reverse_address(point: Coordinates):
    rows = await _lookup("reverse", lat=point.latitude, lon=point.longitude, limit=1)
    address = rows[0].get("formatted") if rows else None
    return {"address": address if isinstance(address, str) and len(address) <= 500 else None}
