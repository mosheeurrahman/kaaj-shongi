from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.core.service_area import in_bangladesh


Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]


class Coordinates(BaseModel):
    latitude: float = Field(strict=True, allow_inf_nan=False, ge=-90, le=90)
    longitude: float = Field(strict=True, allow_inf_nan=False, ge=-180, le=180)

    @model_validator(mode="after")
    def check_area(self):
        if not in_bangladesh(self.latitude, self.longitude):
            raise ValueError("Select a location inside Bangladesh.")
        return self


class LocationUpdateRequest(Coordinates):
    address: Address


class ProfileLocation(BaseModel):
    # Legacy accounts may edit other fields without supplying a new pin.
    address: Address | None = None
    latitude: float | None = Field(default=None, strict=True, allow_inf_nan=False)
    longitude: float | None = Field(default=None, strict=True, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_changes(self):
        fields = {"address", "latitude", "longitude"}
        if self.model_fields_set & fields:
            LocationUpdateRequest.model_validate(self.model_dump(include=fields))
        return self


class AddressSearch(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


class NearbyProvidersRequest(Coordinates):
    radius_km: float = Field(default=10, gt=0, le=500)
