import time
from datetime import datetime, timezone

from app.config import settings

_started_at = time.time()


class AppInfo:
    @staticmethod
    def get_info() -> dict:
        return {
            "name": settings.app_name,
            "version": settings.version,
            "description": "Bringing Trusted Professionals and Reliable Services Closer to You.",
        }

    @staticmethod
    def get_status() -> dict:
        return {
            "status": "ok",
            "uptimeSeconds": round(time.time() - _started_at),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }