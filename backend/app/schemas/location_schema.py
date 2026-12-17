from pydantic import BaseModel, Field


class LocationUpdateRequest(BaseModel):
    address: str = Field(
        min_length=3,
        max_length=500,
        description="Full address of the location",
    )


class LocationResponse(BaseModel):
    address: str
    latitude: float
    longitude: float


class NearbyProvidersRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=10, gt=0, le=500)