from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kaaj-Shongi API"
    version: str = "1.0.0"
    environment: str = "development"
    frontend_url: str = "http://localhost:5173"

    database_url: str

    @property
    def frontend_urls(self) -> list[str]:
        return [u.strip() for u in self.frontend_url.split(",") if u.strip()]


settings = Settings()