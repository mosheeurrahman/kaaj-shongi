import httpx
from supabase import acreate_client, AsyncClientOptions

from app.storage_config import storage_settings


async def create_supabase_client(http_client: httpx.AsyncClient):
    options = AsyncClientOptions(httpx_client=http_client)

    return await acreate_client(
        storage_settings.supabase_url,
        storage_settings.supabase_secret_key.get_secret_value(),
        options=options
    )