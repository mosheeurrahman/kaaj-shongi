
from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers import provider_profile_controller
from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.provider_profile_schema import ProviderProfileUpdate


router = APIRouter(
    prefix="/api/provider/profile",
    tags=["Provider Profile"],
)


@router.put("/me")
async def update_my_provider_profile(
    data: ProviderProfileUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await provider_profile_controller.update_provider_profile(
        db,
        current_user,
        data,
    )


@router.post("/me/picture")
async def upload_my_provider_profile_picture(
    request: Request,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await provider_profile_controller.upload_provider_profile_picture(
        request,
        db,
        current_user,
        file,
    )
