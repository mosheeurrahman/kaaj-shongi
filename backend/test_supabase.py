import asyncio
import httpx

from app.storage import create_supabase_client


async def test_supabase():
    async with httpx.AsyncClient(timeout=60.0) as http_client:
        supabase = await create_supabase_client(http_client)
        buckets = await supabase.storage.list_buckets()

        print("Supabase connection successful!")
        print("\nAvailable buckets:")

        for bucket in buckets:
            print("-", bucket.name)


if __name__ == "__main__":
    asyncio.run(test_supabase()) 