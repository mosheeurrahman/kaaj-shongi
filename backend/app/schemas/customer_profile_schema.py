from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.location_schema import ProfileLocation


class CustomerProfileUpdate(ProfileLocation):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    phone_no: str | None = Field(default=None, max_length=25)


class CustomerProfile(BaseModel):
    id: UUID
    name: str
    email: str
    phone_no: str | None
    address: str | None
    latitude: float | None
    longitude: float | None
    created_at: datetime
