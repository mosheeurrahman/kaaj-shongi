from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator


class ProviderProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None
    phone_no: Annotated[str, StringConstraints(max_length=25)] | None = None
    address: str | None = None
    bio: str | None = None

    @field_validator("name")
    @classmethod
    def require_name_if_supplied(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Name cannot be null")
        return value

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one profile field")
        return self


class ProviderOwnProfile(BaseModel):
    id: UUID
    name: str
    email: str
    phone_no: str | None
    address: str | None
    bio: str | None
    profile_pic_path: str | None
    created_at: datetime
