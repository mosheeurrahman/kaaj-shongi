
from fastapi import APIRouter

from app.routes.health_routes import router as health_router
from app.routes.auth_routes import router as auth_router

router = APIRouter()

router.include_router(health_router)
router.include_router(auth_router)
