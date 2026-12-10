
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class PortfolioResponse(BaseModel):
    id: UUID
    service_id: UUID
    added_date: datetime
    file_location: str
