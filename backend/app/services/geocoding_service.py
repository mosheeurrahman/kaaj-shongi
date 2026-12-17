import httpx

from fastapi import HTTPException
from app.config import settings


async def geocode_address(address: str) -> dict:
    """
    Convert a human-readable address into latitude and longitude
    using the Geoapify Geocoding API.
    """

    api_key = settings.geoapify_api_key.get_secret_value()

    url = "https://api.geoapify.com/v1/geocode/search"

    params = {
        "text": address,
        "apiKey": api_key,
        "format": "json",
        "limit": 1,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Address geocoding service is unavailable.",
        )

    results = data.get("results", [])

    if not results:
        raise HTTPException(
            status_code=404,
            detail="Could not find coordinates for this address.",
        )

    location = results[0]

    return {
        "latitude": location["lat"],
        "longitude": location["lon"],
        "formatted_address": location.get("formatted", address),
    }