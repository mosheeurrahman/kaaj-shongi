from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import review_service


async def get_dashboard(current_user: dict, db: AsyncSession) -> dict:
    return await review_service.get_review_dashboard(current_user, db)


async def get_provider_reviews(provider_id: UUID, db: AsyncSession) -> dict:
    return await review_service.get_provider_reviews(provider_id, db)


# -- review: Forwards review creation fields to review_service
async def create_review(
    booking_id: UUID, rating: int, comment: str, current_user: dict, db: AsyncSession
) -> dict:
    return await review_service.create_review(booking_id, rating, comment, current_user, db)


# -- review: Forwards review update fields to review_service
async def update_review(
    review_id: UUID, rating: int, comment: str, current_user: dict, db: AsyncSession
) -> dict:
    return await review_service.update_review(review_id, rating, comment, current_user, db)


async def delete_review(review_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    return await review_service.delete_review(review_id, current_user, db)


async def create_reply(review_id: UUID, body: str, current_user: dict, db: AsyncSession) -> dict:
    return await review_service.create_reply(review_id, body, current_user, db)


async def update_reply(review_id: UUID, body: str, current_user: dict, db: AsyncSession) -> dict:
    return await review_service.update_reply(review_id, body, current_user, db)


async def delete_reply(review_id: UUID, current_user: dict, db: AsyncSession) -> dict:
    return await review_service.delete_reply(review_id, current_user, db)
