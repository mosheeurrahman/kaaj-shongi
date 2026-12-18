from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_name: str = "KaajShongi API"
    version: str = "1.0.0"
    environment: str = "development"
    frontend_url: str = "http://localhost:5173"

    database_url: str
    supabase_url: str
    supabase_secret_key: SecretStr

    geoapify_api_key: SecretStr

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    admin_name: str = ""
    admin_email: str = ""
    admin_password: SecretStr = SecretStr("")

    # Feature 2.1: Google Calendar OAuth settings (optional until configured)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:5000/api/calendar/google/callback"

    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.1-flash-lite"

    brevo_api_key: SecretStr = SecretStr("")
    brevo_sender_email: str = ""
    brevo_sender_name: str = "KaajShongi"
    otp_hash_secret: SecretStr = SecretStr("")

    gmail_client_id: str = ""
    gmail_client_secret: SecretStr = SecretStr("")
    gmail_refresh_token: SecretStr = SecretStr("")
    gmail_sender_email: str = ""

    stripe_secret_key: SecretStr = SecretStr("")
    stripe_webhook_secret: SecretStr = SecretStr("")
    provider_commission_bps: int = Field(default=0, ge=0, le=10000)

    @property
    def frontend_urls(self) -> list[str]:
        return [u.strip() for u in self.frontend_url.split(",") if u.strip()]


settings = Settings()
