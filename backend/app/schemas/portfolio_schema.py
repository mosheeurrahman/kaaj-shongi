from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, HttpUrl, field_validator


class PortfolioCreate(BaseModel):
    folder_url: HttpUrl

    @field_validator("folder_url")
    @classmethod
    def validate_google_drive_folder(cls, value):
        if (
            value.host not in {"drive.google.com", "www.drive.google.com"}
            or not value.path.startswith("/drive/folders/")
        ):
            raise ValueError("Please provide a valid Google Drive folder link.")

        return value


class PortfolioResponse(BaseModel):
    id: UUID
    service_id: UUID
    added_date: datetime
    folder_url: HttpUrl