from fastapi import APIRouter

from app.routes.booking_request_routes import router as booking_request_router
from app.routes.health_routes import router as health_router

router = APIRouter()
router.include_router(health_router)
router.include_router(booking_request_router)
