import asyncio
import httpx
from pathlib import Path
from uuid import uuid4

from app.storage import create_supabase_client


async def test_upload():
    image_file = Path("test-image.jpg")

    if not image_file.exists():
        raise FileNotFoundError("test-image.jpg not found")

    image_bytes = image_file.read_bytes()

    async with httpx.AsyncClient(timeout=60.0) as http_client:
        supabase = await create_supabase_client(http_client)

        bucket = supabase.storage.from_("problem_image")
        image_path = f"test/{uuid4().hex}.jpg"

        await bucket.upload(
            path=image_path,
            file=image_bytes,
            file_options={
                "content-type": "image/jpeg",
                "upsert": "false"
            }
        )

        print("Image uploaded successfully!")
        print("Storage path:", image_path)

        signed_response = await bucket.create_signed_url(
            image_path,
            60
        )

        print("\nSigned URL response:")
        print(signed_response)


if __name__ == "__main__":
    asyncio.run(test_upload())