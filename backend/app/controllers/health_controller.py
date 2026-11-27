from app.models.app_info_model import AppInfo


def get_root() -> dict:
    return {"message": "Welcome to the KaajShongi API 🚀", **AppInfo.get_info()}


def get_health() -> dict:
    return AppInfo.get_status()