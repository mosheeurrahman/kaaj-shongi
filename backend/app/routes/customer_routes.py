from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import booking_controller, customer_profile_controller
from app.schemas.customer_profile_schema import CustomerProfile, CustomerProfileUpdate
from app.core.dependencies import get_current_user
from app.database import get_db


router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("/me/bookings")
async def get_customer_bookings(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await booking_controller.get_customer_bookings(db, current_user)


@router.get("/me/profile", response_model=CustomerProfile)
async def get_my_profile(db: AsyncSession = Depends(get_db), current_user: dict = Depends(get_current_user)):
    return await customer_profile_controller.my_profile(db, current_user)


@router.put("/me/profile", response_model=CustomerProfile)
async def update_my_profile(
    data: CustomerProfileUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await customer_profile_controller.my_profile(db, current_user, data)
