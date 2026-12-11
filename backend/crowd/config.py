from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str
    jwt_secret: str
    jwt_issuer: str = "crowd-api"
    jwt_access_ttl_minutes: int = 15
    payment_webhook_secret: str
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    @field_validator("jwt_secret", "payment_webhook_secret")
    @classmethod
    def require_long_secret(cls, value: str) -> str:
        if len(value.encode("utf-8")) < 32:
            raise ValueError("Secrets must contain at least 32 bytes")
        return value

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
