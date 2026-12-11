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
    verification_code_secret: str = "local-only-verification-code-secret-change-before-deployment"
    verification_provider: str = "development"
    allow_dev_verification_codes: bool = True
    aws_region: str = "ap-south-1"
    aws_ses_from_address: str | None = None
    aws_sms_origination_identity: str | None = None
    aws_india_entity_id: str | None = None
    aws_india_template_id: str | None = None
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

    @property
    def verification_delivery_ready(self) -> bool:
        if self.app_env.lower() == "development" and self.verification_provider == "development":
            return self.allow_dev_verification_codes
        if self.verification_provider != "aws":
            return False
        if self.aws_region not in {"ap-south-1", "ap-south-2"}:
            return False
        if len(
            self.verification_code_secret.encode("utf-8")
        ) < 32 or self.verification_code_secret.startswith("local-only-"):
            return False
        return all(
            (
                self.aws_ses_from_address,
                self.aws_sms_origination_identity,
                self.aws_india_entity_id,
                self.aws_india_template_id,
            )
        )


settings = Settings()
