from io import BytesIO

import httpx
from fastapi import HTTPException, UploadFile
from PIL import Image
from supabase import acreate_client, AsyncClientOptions

from app.storage_config import storage_settings


PROBLEM_IMAGE_BUCKET = "problem_image"
MAX_PROBLEM_IMAGES = 5
PROBLEM_IMAGE_MAX_BYTES = 5 * 1024 * 1024


async def create_supabase_client(http_client: httpx.AsyncClient):
    options = AsyncClientOptions(httpx_client=http_client)

    return await acreate_client(
        storage_settings.supabase_url,
        storage_settings.supabase_secret_key.get_secret_value(),
        options=options
    )


async def validate_problem_images(files: list[UploadFile]) -> list[tuple[bytes, str, str]]:
    if not 1 <= len(files) <= MAX_PROBLEM_IMAGES:
        raise HTTPException(400, "Upload minimum 1 and maximum 5 images")

    validated = []
    for file in files:
        content = await file.read(PROBLEM_IMAGE_MAX_BYTES + 1)
        if not content or len(content) > PROBLEM_IMAGE_MAX_BYTES:
            raise HTTPException(400, "Each image must be under 5 MB")
        if content.startswith(b"\xff\xd8\xff"):
            content_type, extension = "image/jpeg", "jpg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            content_type, extension = "image/png", "png"
        elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
            content_type, extension = "image/webp", "webp"
        else:
            raise HTTPException(400, "Only valid JPEG, PNG and WebP images are allowed")
        if file.content_type != content_type:
            raise HTTPException(400, "Image content does not match its file type")
        validated.append((content, content_type, extension))
    return validated


def validate_still_image(content, mime):
    # File signatures alone do not establish that the entire image decodes.
    try:
        with Image.open(BytesIO(content), formats=["PNG", "JPEG", "WEBP"]) as image:
            if (image.width * image.height > 25_000_000 or image.get_format_mimetype() != mime
                    or getattr(image, "is_animated", False)):
                raise ValueError
            image.verify()
        with Image.open(BytesIO(content)) as image:
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "Use a valid, still JPEG, PNG or WebP image up to 25 megapixels.") from None


async def sign_problem_image(bucket, path: str) -> str:
    if path.startswith("provider-responses/"):
        raise HTTPException(403, "Confidential response evidence cannot be shared by link.")
    signed = await bucket.create_signed_url(path, 3600)
    return signed["signedURL"]
