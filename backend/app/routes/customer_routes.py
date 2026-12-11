from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import booking_controller
from app.core.dependencies import get_current_user
from app.database import get_db


router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("/me/bookings")
async def get_customer_bookings(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await booking_controller.get_customer_bookings(db, current_user)
