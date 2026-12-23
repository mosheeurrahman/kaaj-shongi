from fastapi import HTTPException, UploadFile


PROVIDER_IMAGE_BUCKET = "portfolio_image"
PROVIDER_IMAGE_MAX_BYTES = 5 * 1024 * 1024


def image_format(content: bytes) -> tuple[str, str] | None:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


async def read_provider_image(file: UploadFile, size_error: str) -> tuple[bytes, str, str]:
    content = await file.read(PROVIDER_IMAGE_MAX_BYTES + 1)
    if not content or len(content) > PROVIDER_IMAGE_MAX_BYTES:
        raise HTTPException(400, size_error)

    detected = image_format(content)
    if not detected:
        raise HTTPException(400, "Only valid JPEG, PNG and WebP images are allowed.")
    content_type, extension = detected
    if file.content_type != content_type:
        raise HTTPException(400, "Image content does not match its file type.")
    return content, content_type, extension
