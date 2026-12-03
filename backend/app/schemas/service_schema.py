
from pydantic import BaseModel, Field
from uuid import UUID
from decimal import Decimal


class ServiceCreate(BaseModel):
    category_id: UUID
    service_name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    included_details: str | None = None
    excluded_details: str | None = None


class ServiceUpdate(BaseModel):
    category_id: UUID | None = None
    service_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=150,
    )
    description: str | None = None
    price: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    included_details: str | None = None
    excluded_details: str | None = None
    active: bool | None = None


class ServiceResponse(BaseModel):
    service_id: UUID
    provider_id: UUID
    category_id: UUID
    service_name: str
    description: str | None
    price: Decimal
    included_details: str | None
    excluded_details: str | None
    active: bool
