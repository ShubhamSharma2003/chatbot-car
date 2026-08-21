from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class Car(BaseModel):
    id: str | None = None
    slug: str
    brand: str
    model: str
    display_name: str
    body_type: str | None = None
    price_min_lakh: float
    price_max_lakh: float
    fuel_types: list[str] = Field(default_factory=list)
    transmissions: list[str] = Field(default_factory=list)
    seating_capacity: int | None = None
    engine_min_cc: int | None = None
    engine_max_cc: int | None = None
    mileage_min_kmpl: float | None = None
    mileage_max_kmpl: float | None = None
    power_min_bhp: float | None = None
    power_max_bhp: float | None = None
    drive_type: str | None = None
    features: list[str] = Field(default_factory=list)
    specifications: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
    image_url: str | None = None
    source_url: str
    scraped_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("fuel_types", "transmissions", "features", mode="before")
    @classmethod
    def ensure_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [part.strip() for part in value.split("/") if part.strip()]
        return list(value)

    def compact(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.display_name,
            "brand": self.brand,
            "body_type": self.body_type,
            "price_lakh": [self.price_min_lakh, self.price_max_lakh],
            "fuel_types": self.fuel_types,
            "transmissions": self.transmissions,
            "seats": self.seating_capacity,
            "engine_cc": [self.engine_min_cc, self.engine_max_cc],
            "mileage_kmpl": [self.mileage_min_kmpl, self.mileage_max_kmpl],
            "power_bhp": [self.power_min_bhp, self.power_max_bhp],
            "drive_type": self.drive_type,
            "features": self.features,
            "specifications": self.specifications,
            "source_url": self.source_url,
            "scraped_at": self.scraped_at.isoformat(),
        }


class CarFilters(BaseModel):
    budget_min_lakh: float | None = Field(default=None, ge=0)
    budget_max_lakh: float | None = Field(default=None, ge=0)
    brand: str | None = None
    body_type: str | None = None
    fuel_type: str | None = None
    transmission: str | None = None
    seats: int | None = Field(default=None, ge=2, le=12)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=12)


class IntentName(str, Enum):
    SEARCH = "search"
    DETAILS = "details"
    COMPARE = "compare"
    RECOMMEND = "recommend"
    GENERAL = "general"


class DrivingContext(str, Enum):
    CITY = "city"
    RURAL = "rural"
    DESERT = "desert"
    MIXED = "mixed"
    UNSPECIFIED = "unspecified"


class ParsedIntent(BaseModel):
    intent: IntentName = IntentName.GENERAL
    car_names: list[str] = Field(default_factory=list)
    filters: CarFilters = Field(default_factory=CarFilters)
    driving_context: DrivingContext = DrivingContext.UNSPECIFIED
    priorities: list[str] = Field(default_factory=list)
    requested_fields: list[str] = Field(default_factory=list)


class SourceLink(BaseModel):
    label: str
    url: str
    scraped_at: datetime


class ChatResponse(BaseModel):
    answer: str
    intent: IntentName
    cars: list[Car] = Field(default_factory=list)
    sources: list[SourceLink] = Field(default_factory=list)
    used_llm: bool = False


class CompareRequest(BaseModel):
    car_names: list[str] = Field(min_length=2, max_length=4)
