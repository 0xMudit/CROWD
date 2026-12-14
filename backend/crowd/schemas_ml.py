from pydantic import BaseModel, Field


class PriceSuggestionInput(BaseModel):
    category: str = Field(min_length=2, max_length=40)
    condition: str = Field(pattern=r"^(new|like_new|good|fair|collectible)$")
    city: str | None = Field(default=None, max_length=80)
    starting_price_paise: int = Field(gt=0, le=2_000_000_000)
    shipping_paise: int = Field(default=0, ge=0, le=10_000_000)


from datetime import datetime


class ListingTriageInput(BaseModel):
    title: str = Field(min_length=5, max_length=140)
    description: str = Field(min_length=20, max_length=5000)
    category: str = Field(min_length=2, max_length=40)
    condition: str = Field(default="good", pattern=r"^(new|like_new|good|fair|collectible)$")
    city: str | None = Field(default=None, max_length=80)
    image_count: int = Field(default=1, ge=1, le=10)
    starting_price_paise: int | None = Field(default=None, gt=0, le=2_000_000_000)
    shipping_paise: int | None = Field(default=None, ge=0, le=10_000_000)
    reserve_price_paise: int | None = Field(default=None, gt=0, le=2_000_000_000)
    start_at: datetime | None = None
    end_at: datetime | None = None
