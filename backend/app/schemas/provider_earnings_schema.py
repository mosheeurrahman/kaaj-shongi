from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


EarningsPeriod = Literal["day", "week", "month"]


class EarningsFilters(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    category_id: UUID | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        return self


class EarningsSeriesQuery(EarningsFilters):
    period: EarningsPeriod = "day"


class EarningsCategoriesQuery(EarningsFilters):
    limit: int = Field(default=10, ge=1, le=100)


class EarningsHistoryQuery(EarningsFilters):
    page: int = Field(default=1, ge=1, le=1_000_000)
    limit: int = Field(default=20, ge=1, le=100)


class EarningsAmounts(BaseModel):
    gross_poisha: int
    commission_poisha: int
    refund_poisha: int
    net_poisha: int


class EarningsTotals(EarningsAmounts):
    paid_completed_jobs: int
    average_net_poisha: int


class EarningsSummary(BaseModel):
    currency: Literal["bdt"]
    lifetime: EarningsTotals
    filtered: EarningsTotals
    completed_jobs: int


class EarningsPoint(EarningsAmounts):
    period_start: date
    paid_completed_jobs: int


class EarningsSeries(BaseModel):
    currency: Literal["bdt"]
    period: EarningsPeriod
    items: list[EarningsPoint]


class CategoryEarnings(EarningsAmounts):
    category_id: UUID
    category_name: str


class RankedCategoryEarnings(CategoryEarnings):
    paid_completed_jobs: int


class EarningsCategories(BaseModel):
    currency: Literal["bdt"]
    items: list[RankedCategoryEarnings]


class EarningsJob(EarningsAmounts):
    booking_id: UUID
    payment_id: UUID
    checkout_transaction_id: UUID
    refund_transaction_id: UUID | None
    currency: Literal["bdt"]
    payment_status: Literal["paid", "partially_refunded", "refunded"]
    recognized_at: datetime
    original_net_poisha: int
    completed_at: datetime
    paid_at: datetime
    refunded_at: datetime | None
    commission_bps: int


class EarningsJobDetail(EarningsJob):
    platform_fee_poisha: int
    tax_amount_poisha: int
    customer_total_paid_poisha: int
    categories: list[CategoryEarnings]


class EarningsHistory(BaseModel):
    items: list[EarningsJob]
    page: int
    limit: int
    has_more: bool
