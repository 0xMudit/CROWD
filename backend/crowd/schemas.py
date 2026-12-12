import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)


class RegisterInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=2, max_length=80)
    phone_e164: str = Field(pattern=r"^\+91[6-9]\d{9}$")
    city: str | None = Field(default=None, max_length=80)
    pincode: str | None = None

    @field_validator("display_name", "city")
    @classmethod
    def strip_profile_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("phone_e164")
    @classmethod
    def valid_indian_phone(cls, value: str) -> str:
        if not re.fullmatch(r"\+91[6-9]\d{9}", value):
            raise ValueError("Use an Indian mobile number in +91XXXXXXXXXX format")
        return value

    @field_validator("pincode")
    @classmethod
    def valid_pincode(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[1-9][0-9]{5}", value):
            raise ValueError("Enter a valid 6-digit Indian PIN code")
        return value


class LoginInput(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class VerificationInput(BaseModel):
    verification_session: UUID
    channel: Literal["email", "phone"]
    code: str = Field(pattern=r"^\d{6}$")


class VerificationResendInput(BaseModel):
    email: EmailStr
    phone_e164: str = Field(pattern=r"^\+91[6-9]\d{9}$")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class NotificationPreferenceInput(BaseModel):
    category: Literal["bidding", "orders", "shipping", "security"]
    email_enabled: bool
    push_enabled: bool
    in_app_enabled: bool


class PushDeviceInput(BaseModel):
    platform: Literal["ios", "android"]
    device_token: str = Field(min_length=20, max_length=4096)

    @field_validator("device_token")
    @classmethod
    def normalize_device_token(cls, value: str) -> str:
        value = value.strip()
        if not value or any(char.isspace() for char in value):
            raise ValueError("Device token is invalid")
        return value


class TokenOutput(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str


class DemoSellerVerification(BaseModel):
    pan: str = Field(pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$")


class SellerReviewInput(BaseModel):
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(default="", max_length=1000)

    @field_validator("review_text")
    @classmethod
    def protect_contact_data(cls, value: str) -> str:
        value = value.strip()
        if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", value) or re.search(
            r"(?:\+91[ -]?)?[6-9]\d{9}", value
        ):
            raise ValueError("Do not include personal email addresses or phone numbers in reviews")
        return value


class SellerReviewReportInput(BaseModel):
    reason_code: Literal["fraud", "abuse", "privacy", "irrelevant", "other"]
    details: str = Field(default="", max_length=300)

    @field_validator("details")
    @classmethod
    def trim_details(cls, value: str) -> str:
        return value.strip()


class SellerReviewDecisionInput(BaseModel):
    status: Literal["published", "hidden", "rejected"]


class SellerReviewReportDecisionInput(BaseModel):
    status: Literal["resolved", "dismissed"]


LocalPhoto = Annotated[str, Field(pattern=r"^/v1/media/photos/[a-f0-9]{32}/[a-f0-9]{64}\.jpg$")]
ListingPhoto = HttpUrl | LocalPhoto


class AuctionCreate(BaseModel):
    title: str = Field(min_length=5, max_length=140)
    description: str = Field(min_length=20, max_length=5000)
    category: str = Field(min_length=2, max_length=40)
    condition: str = Field(pattern=r"^(new|like_new|good|fair|collectible)$")
    image_urls: list[ListingPhoto] = Field(min_length=1, max_length=10)
    city: str = Field(min_length=2, max_length=80)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    starting_price_paise: int = Field(gt=0, le=2_000_000_000)
    shipping_paise: int = Field(default=0, ge=0, le=10_000_000)
    reserve_price_paise: int | None = Field(default=None, gt=0, le=2_000_000_000)
    start_at: datetime | None = None
    end_at: datetime

    @field_validator("title", "description", "city", "category")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @field_validator("image_urls")
    @classmethod
    def require_https_images(cls, values: list[ListingPhoto]) -> list[ListingPhoto]:
        if any(isinstance(url, HttpUrl) and url.scheme != "https" for url in values):
            raise ValueError("Image URLs must use HTTPS")
        return values

    @model_validator(mode="after")
    def dates_and_reserve(self):
        now = datetime.now(UTC)
        start = self.start_at or now
        if start.tzinfo is None or self.end_at.tzinfo is None:
            raise ValueError("Auction times must include a timezone")
        if start < now - timedelta(seconds=30):
            raise ValueError("Auction start cannot be in the past")
        if not timedelta(hours=1) <= self.end_at - start <= timedelta(days=14):
            raise ValueError("Auction duration must be between 1 hour and 14 days")
        if (
            self.reserve_price_paise is not None
            and self.reserve_price_paise < self.starting_price_paise
        ):
            raise ValueError("Reserve price cannot be below the starting price")
        self.start_at = start
        self.city = self.city.strip()
        self.category = self.category.strip().lower()
        return self


class AuctionPatch(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=140)
    description: str | None = Field(default=None, min_length=20, max_length=5000)
    category: str | None = Field(default=None, min_length=2, max_length=40)
    condition: str | None = Field(default=None, pattern=r"^(new|like_new|good|fair|collectible)$")
    image_urls: list[ListingPhoto] | None = Field(default=None, min_length=1, max_length=10)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    pincode: str | None = Field(default=None, pattern=r"^[1-9][0-9]{5}$")
    starting_price_paise: int | None = Field(default=None, gt=0, le=2_000_000_000)
    shipping_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    reserve_price_paise: int | None = Field(default=None, gt=0, le=2_000_000_000)
    start_at: datetime | None = None
    end_at: datetime | None = None

    @field_validator("image_urls")
    @classmethod
    def require_https_images(cls, values: list[ListingPhoto] | None) -> list[ListingPhoto] | None:
        if values is not None and any(
            isinstance(url, HttpUrl) and url.scheme != "https" for url in values
        ):
            raise ValueError("Image URLs must use HTTPS")
        return values

    @field_validator("title", "description", "category", "city", mode="before")
    @classmethod
    def strip_patch_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class BidInput(BaseModel):
    amount_paise: int = Field(gt=0, le=2_000_000_000)


class ShippingInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone_e164: str = Field(pattern=r"^\+91[6-9][0-9]{9}$")
    address: str = Field(min_length=8, max_length=500)
    city: str = Field(min_length=2, max_length=80)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")


class ShipmentInput(BaseModel):
    carrier_name: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9 ._-]+$")
    tracking_reference: str = Field(min_length=4, max_length=100, pattern=r"^[A-Za-z0-9._/-]+$")


class CarrierShipmentEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:-]+$")
    order_id: UUID
    tracking_reference: str = Field(min_length=4, max_length=100)
    status: Literal["in_transit", "delayed", "out_for_delivery", "delivered", "exception", "lost"]
    occurred_at: datetime | None = None

    @field_validator("occurred_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Carrier event time must include a timezone")
        return value


class WebhookInput(BaseModel):
    event_id: str = Field(min_length=1, max_length=120)
    event_type: str
    order_id: str
    amount_paise: int = Field(gt=0)
    currency: str = Field(default="INR", pattern=r"^INR$")


class PaymentRefundInput(BaseModel):
    payment_intent_id: UUID
    amount_paise: int = Field(ge=100, le=2_000_000_000)
    reason_code: Literal[
        "late_success", "buyer_request", "seller_cancellation", "chargeback_resolution", "other"
    ]


class PaymentAnomalyResolutionInput(BaseModel):
    resolution_code: Literal[
        "duplicate_confirmed", "provider_status_confirmed", "refund_issued", "no_action"
    ]


class AuctionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    seller_id: str
    title: str
    description: str
    category: str
    condition: str
    image_urls: list[str]
    city: str
    pincode: str
    starting_price_paise: int
    shipping_paise: int
    current_bid_paise: int | None
    status: str
    start_at: datetime
    end_at: datetime
    extension_count: int
