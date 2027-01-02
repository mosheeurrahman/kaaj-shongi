from datetime import datetime
from uuid import UUID
from typing import Literal
from pydantic import BaseModel


MarketplaceSort = Literal["recommended", "nearest", "lowest_price"]


class CategoryItem(BaseModel):
    id: UUID
    name: str
    description: str | None = None
    active: bool
    service_count: int = 0


class CategoryListResponse(BaseModel):
    count: int
    categories: list[CategoryItem]


# -- search: Output item returned for each service in marketplace search
class ServiceSearchItem(BaseModel):
    review_count: int = 0
    distance_km: float | None = None
    is_verified: bool
    average_rating: float
    service_id: UUID
    service_name: str
    description: str | None = None
    price: float
    included_details: str | None = None
    excluded_details: str | None = None
    category_id: UUID
    category_name: str
    provider_id: UUID
    provider_name: str
    provider_address: str | None = None
    provider_profile_pic_path: str | None = None


class ServiceSearchResponse(BaseModel):
    count: int
    services: list[ServiceSearchItem]


class ProviderSummaryItem(BaseModel):
    profile_pic_url: str | None = None
    review_count: int = 0
    service_names: list[str] = []
    is_verified: bool
    average_rating: float
    id: UUID
    name: str
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    distance_km: float | None = None
    profile_pic_path: str | None = None
    bio: str | None = None
    service_count: int
    min_price: float | None = None
    max_price: float | None = None

class ProviderListResponse(BaseModel):
    count: int
    providers: list[ProviderSummaryItem]


class PortfolioItem(BaseModel):
    id: UUID
    file_location: str
    added_date: datetime


class ProviderServiceDetail(BaseModel):
    service_id: UUID
    service_name: str
    description: str | None = None
    price: float
    included_details: str | None = None
    excluded_details: str | None = None
    category_id: UUID
    category_name: str
    portfolio: list[PortfolioItem] = []


class ProviderProfileResponse(BaseModel):
    is_verified: bool
    average_rating: float
    id: UUID
    name: str
    email: str
    phone_no: str | None = None
    address: str | None = None
    profile_pic_path: str | None = None
    bio: str | None = None
    created_at: datetime
    services: list[ProviderServiceDetail] = []
