from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import review_controller as controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.review_schema import (
    CreateReviewRequest,
    DeleteReviewResponse,
    ProviderReviewsResponse,
    ReviewDashboardResponse,
    ReviewItem,
    ReviewReplyRequest,
    UpdateReviewRequest,
)

router = APIRouter(
    prefix="/api/reviews",
    tags=["Reviews & Ratings"],
)


@router.get("/dashboard", response_model=ReviewDashboardResponse)
async def get_reviews_dashboard(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.get_dashboard(current_user, db)


@router.get("/providers/{provider_id}", response_model=ProviderReviewsResponse)
async def list_provider_reviews(
    provider_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await controller.get_provider_reviews(provider_id, db)


# -- review: Creates a new customer review for a completed booking
@router.post("", response_model=ReviewItem, status_code=201)
async def submit_review(
    data: CreateReviewRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.create_review(data.booking_id, data.rating, data.comment, current_user, db)


# -- review: Updates an existing customer review
@router.patch("/{review_id}", response_model=ReviewItem)
async def edit_review(
    review_id: UUID,
    data: UpdateReviewRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.update_review(review_id, data.rating, data.comment, current_user, db)


@router.delete("/{review_id}", response_model=DeleteReviewResponse)
async def remove_review(
    review_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.delete_review(review_id, current_user, db)


@router.post("/{review_id}/reply", response_model=ReviewItem, status_code=201)
async def add_review_reply(
    review_id: UUID,
    data: ReviewReplyRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.create_reply(review_id, data.body, current_user, db)


@router.patch("/{review_id}/reply", response_model=ReviewItem)
async def edit_review_reply(
    review_id: UUID,
    data: ReviewReplyRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.update_reply(review_id, data.body, current_user, db)


@router.delete("/{review_id}/reply", response_model=ReviewItem)
async def remove_review_reply(
    review_id: UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await controller.delete_reply(review_id, current_user, db)
