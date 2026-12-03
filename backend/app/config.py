from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "KaajShongi API"
    version: str = "1.0.0"
    environment: str = "development"
    frontend_url: str = "http://localhost:5173"

    database_url: str

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    @property
    def frontend_urls(self) -> list[str]:
        return [u.strip() for u in self.frontend_url.split(",") if u.strip()]


settings = Settings()