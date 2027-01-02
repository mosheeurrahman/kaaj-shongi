from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field


class ReviewReplyItem(BaseModel):
    reply_id: UUID
    review_id: UUID
    provider_id: UUID
    body: str
    created_at: datetime
    updated_at: datetime


# -- review: Output item returned for each review
class ReviewItem(BaseModel):
    review_id: UUID
    booking_id: UUID
    customer_id: UUID
    customer_name: str
    provider_id: UUID
    provider_name: str
    appointment_date: date | None = None
    service_names: list[str] = []
    rating: int = Field(ge=1, le=5)
    comment: str
    created_at: datetime
    updated_at: datetime
    reply: ReviewReplyItem | None = None
    provider_average_rating: float = 0.0
    provider_total_reviews: int = 0


class PendingReviewBookingItem(BaseModel):
    booking_id: UUID
    provider_id: UUID
    provider_name: str
    appointment_date: date
    slot_numbers: list[int] = []
    service_names: list[str] = []


class ReviewSummaryStats(BaseModel):
    average_rating: float = 0.0
    total_reviews: int = 0


class ReviewDashboardResponse(BaseModel):
    role: Literal["customer", "provider"]
    summary: ReviewSummaryStats
    pending_bookings: list[PendingReviewBookingItem] = []
    reviews: list[ReviewItem] = []


class ProviderReviewsResponse(BaseModel):
    provider_id: UUID
    average_rating: float = 0.0
    total_reviews: int = 0
    reviews: list[ReviewItem] = []


# -- review: Input payload schemas for creating and updating reviews
class CreateReviewRequest(BaseModel):
    booking_id: UUID
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=2000)


class UpdateReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=2000)


class ReviewReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class DeleteReviewResponse(BaseModel):
    deleted: bool
    review_id: UUID
    message: str
