from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str
    jwt_secret: str
    jwt_issuer: str = "crowd-api"
    jwt_access_ttl_minutes: int = 15
    payment_webhook_secret: str
    carrier_webhook_secret: str | None = None
    settlement_worker_enabled: bool | None = None
    settlement_worker_poll_seconds: int = Field(default=5, ge=1, le=3600)
    settlement_worker_batch_size: int = Field(default=100, ge=1, le=500)
    outbox_sqs_queue_url: str | None = None
    outbox_publisher_enabled: bool | None = None
    outbox_publisher_poll_seconds: int = Field(default=5, ge=1, le=3600)
    outbox_publisher_batch_size: int = Field(default=25, ge=1, le=100)
    outbox_max_attempts: int = Field(default=10, ge=1, le=100)
    outbox_lease_seconds: int = Field(default=30, ge=5, le=3600)
    outbox_max_backoff_seconds: int = Field(default=900, ge=1, le=86400)
    simulate_checkout: bool = False
    cashfree_client_id: str | None = None
    cashfree_client_secret: str | None = None
    cashfree_environment: str = "sandbox"
    cashfree_api_version: str = "2026-01-01"
    payment_return_url: str | None = None
    payment_notify_url: str | None = None
    verification_code_secret: str = "local-only-verification-code-secret-change-before-deployment"
    verification_provider: str = "development"
    allow_dev_verification_codes: bool = True
    enable_limit: bool = False
    auth_per_minute: int = Field(default=24,ge=1)
    hooks_per_minute: int = Field(default=600,ge=1)
    media_per_minute: int = Field(default=80,ge=1)
    bids_per_minute: int = Field(default=60,ge=1)
    writes_per_minute: int = Field(default=90,ge=1)
    churn_threshold: int = Field(default=12,ge=2)
    failure_threshold: int = Field(default=3,ge=2)
    local_photo_dir: str = ""
    media_bucket: str = ""
    media_cdn: str = ""
    aws_region: str = "ap-south-1"
    aws_ses_from_address: str | None = None
    aws_sms_origination_identity: str | None = None
    aws_india_entity_id: str | None = None
    aws_india_template_id: str | None = None
    aws_sns_ios_platform_arn: str | None = None
    aws_sns_android_platform_arn: str | None = None
    notification_max_attempts: int = Field(default=8, ge=1, le=100)
    notification_lease_seconds: int = Field(default=60, ge=5, le=3600)
    notification_max_backoff_seconds: int = Field(default=3600, ge=1, le=86400)
    notification_worker_poll_seconds: int = Field(default=5, ge=1, le=3600)
    notification_delivery_batch_size: int = Field(default=50, ge=1, le=100)
    auction_stream_max_connections: int = Field(default=1000, ge=1, le=100000)
    auction_stream_max_per_auction: int = Field(default=100, ge=1, le=10000)
    auction_stream_poll_seconds: float = Field(default=1.0, ge=0.25, le=30)
    auction_stream_heartbeat_seconds: int = Field(default=15, ge=5, le=120)
    seller_kyc_provider: str = "okyc"
    okyc_api_base_url: str = "https://api.okyc.stream"
    okyc_secret_key: str | None = None
    okyc_workflow_id: str | None = None
    okyc_webhook_secret: str | None = None
    okyc_redirect_url: str | None = None
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    redis_url: str | None = None
    ml_cache_ttl_seconds: int = Field(default=300, ge=30, le=86400)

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
    def run_settlement_worker(self) -> bool:
        return (
            self.app_env.lower() == "development"
            if self.settlement_worker_enabled is None
            else self.settlement_worker_enabled
        )

    @property
    def run_outbox_publisher(self) -> bool:
        return (
            self.app_env.lower() == "development"
            if self.outbox_publisher_enabled is None
            else self.outbox_publisher_enabled
        )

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

    @property
    def seller_kyc_ready(self) -> bool:
        if self.seller_kyc_provider != "okyc":
            return False
        if not self.okyc_api_base_url.startswith("https://"):
            return False
        if not all((self.okyc_secret_key, self.okyc_workflow_id, self.okyc_webhook_secret)):
            return False
        if len(self.okyc_webhook_secret.encode("utf-8")) < 32:
            return False
        if self.app_env.lower() == "development":
            return self.okyc_secret_key.startswith("sk_test_")
        return self.okyc_secret_key.startswith("sk_live_")

    @property
    def cashfree_api_base_url(self) -> str:
        return (
            "https://sandbox.cashfree.com/pg"
            if self.cashfree_environment == "sandbox"
            else "https://api.cashfree.com/pg"
        )

    @property
    def cashfree_ready(self) -> bool:
        # CROWD has no provider-linked seller onboarding or Easy Split settlements yet.
        # Never permit production collection until that marketplace flow is implemented.
        if self.cashfree_environment != "sandbox":
            return False
        return bool(self.cashfree_client_id and self.cashfree_client_secret)


settings = Settings()
