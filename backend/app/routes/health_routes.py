from fastapi import APIRouter

from app.controllers import health_controller

router = APIRouter()


@router.get("/")
def root():
    return health_controller.get_root()


@router.get("/api/health")
def health():
    return health_controller.get_health()