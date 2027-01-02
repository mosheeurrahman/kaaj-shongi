from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_read_db
from app.schemas.search_schema import (
    CategoryListResponse,
    MarketplaceSort,
    ServiceSearchResponse,
    ProviderListResponse,
    ProviderProfileResponse,
)
from app.controllers.search_controller import (
    get_categories,
    search_services,
    filter_providers,
    get_provider_profile,
)

router = APIRouter(
    prefix="/api/marketplace",
    tags=["Marketplace Search & Discovery"],
)


@router.get("/categories", response_model=CategoryListResponse)
async def list_categories(db: AsyncSession = Depends(get_read_db)):
    return await get_categories(db)


# -- search: Marketplace search endpoint, reads query filters and delegates to search_controller
@router.get("/services/search", response_model=ServiceSearchResponse)
async def search_marketplace_services(
    keyword: str | None = Query(default=None, description="Search keyword for service, category, or provider"),
    category_id: UUID | None = Query(default=None, description="Filter by category UUID"),
    category_name: str | None = Query(default=None, description="Filter by exact category name"),
    service_name: str | None = Query(default=None, description="Filter by service name"),
    min_price: float | None = Query(default=None, ge=0, description="Minimum service price"),
    max_price: float | None = Query(default=None, ge=0, description="Maximum service price"),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=10, gt=0, le=500),
    sort: MarketplaceSort = "recommended",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_read_db),
):
    return await search_services(
        db=db,
        keyword=keyword,
        category_id=category_id,
        category_name=category_name,
        service_name=service_name,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        sort=sort,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )


@router.get("/providers", response_model=ProviderListResponse)
async def list_and_filter_providers(
    request: Request,
    keyword: str | None = Query(default=None, description="Search keyword for provider, service, or category"),
    category_id: UUID | None = Query(default=None, description="Filter by category UUID"),
    service_name: str | None = Query(default=None, description="Filter by service name"),
    min_price: float | None = Query(default=None, ge=0, description="Minimum service price"),
    max_price: float | None = Query(default=None, ge=0, description="Maximum service price"),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=10, gt=0, le=500),
    sort: MarketplaceSort = "recommended",
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_read_db),
):
    return await filter_providers(
        request=request,
        db=db,
        keyword=keyword,
        category_id=category_id,
        service_name=service_name,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        sort=sort,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )


@router.get("/providers/{provider_id}", response_model=ProviderProfileResponse)
async def provider_profile_detail(
    request: Request,
    provider_id: UUID,
    db: AsyncSession = Depends(get_read_db),
):
    return await get_provider_profile(
        request=request,
        db=db,
        provider_id=provider_id,
    )
