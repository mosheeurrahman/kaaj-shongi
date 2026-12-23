
from pydantic import EmailStr, Field, ConfigDict

from app.schemas.location_schema import ProfileLocation


class ProviderProfileUpdate(ProfileLocation):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone_no: str | None = Field(default=None, max_length=25)
    bio: str | None = Field(default=None, max_length=2000)
