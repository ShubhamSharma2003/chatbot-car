from __future__ import annotations

import json
import re
from typing import Any

from openai import AsyncOpenAI
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .models import (
    Car,
    CarFilters,
    ChatMessage,
    DrivingContext,
    IntentName,
    ParsedIntent,
)
from .prompts import INTENT_PROMPT, SYSTEM_PROMPT


INTENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "intent": {
            "type": "string",
            "enum": [item.value for item in IntentName],
        },
        "car_names": {"type": "array", "items": {"type": "string"}},
        "filters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "budget_min_lakh": {"type": ["number", "null"]},
                "budget_max_lakh": {"type": ["number", "null"]},
                "brand": {"type": ["string", "null"]},
                "body_type": {"type": ["string", "null"]},
                "fuel_type": {"type": ["string", "null"]},
                "transmission": {"type": ["string", "null"]},
                "seats": {"type": ["integer", "null"]},
            },
            "required": [
                "budget_min_lakh",
                "budget_max_lakh",
                "brand",
                "body_type",
                "fuel_type",
                "transmission",
                "seats",
            ],
        },
        "driving_context": {
            "type": "string",
            "enum": [item.value for item in DrivingContext],
        },
        "priorities": {"type": "array", "items": {"type": "string"}},
        "requested_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "intent",
        "car_names",
        "filters",
        "driving_context",
        "priorities",
        "requested_fields",
    ],
}


class LLMService:
    def __init__(self, api_key: str | None, model: str):
        self.client = AsyncOpenAI(api_key=api_key) if api_key else None
        self.model = model

    @property
    def available(self) -> bool:
        return self.client is not None

    @retry(
        retry=retry_if_exception_type((TimeoutError, ConnectionError)),
        wait=wait_exponential(multiplier=0.3, min=0.3, max=2),
        stop=stop_after_attempt(2),
        reraise=True,
    )
    async def parse_intent(
        self, message: str, history: list[ChatMessage]
    ) -> ParsedIntent:
        if not self.client:
            return heuristic_intent(message)

        conversation = "\n".join(
            f"{item.role}: {item.content}" for item in history[-6:]
        )
        response = await self.client.responses.create(
            model=self.model,
            instructions=INTENT_PROMPT,
            input=f"Recent conversation:\n{conversation}\n\nCustomer: {message}",
            text={
                "format": {
                    "type": "json_schema",
                    "name": "car_intent",
                    "strict": True,
                    "schema": INTENT_SCHEMA,
                }
            },
            temperature=0,
            max_output_tokens=450,
        )
        return ParsedIntent.model_validate_json(response.output_text)

    async def grounded_answer(
        self,
        message: str,
        history: list[ChatMessage],
        intent: ParsedIntent,
        context: dict[str, Any],
    ) -> str | None:
        if not self.client:
            return None

        response = await self.client.responses.create(
            model=self.model,
            instructions=SYSTEM_PROMPT,
            input=[
                *[
                    {"role": item.role, "content": item.content}
                    for item in history[-6:]
                ],
                {
                    "role": "user",
                    "content": (
                        f"Customer request: {message}\n"
                        f"Detected request: {intent.model_dump(mode='json')}\n"
                        "Verified catalogue/tool result:\n"
                        f"{json.dumps(context, ensure_ascii=False, default=str)}"
                    ),
                },
            ],
            temperature=0.2,
            max_output_tokens=650,
        )
        return response.output_text.strip()


def heuristic_intent(message: str) -> ParsedIntent:
    lower = message.lower()
    if any(term in lower for term in ("desert", "dessert", "sand", "dunes", "dune")):
        driving_context = DrivingContext.DESERT
    elif "mixed" in lower or (
        "city" in lower
        and any(term in lower for term in ("highway", "village", "rural"))
    ):
        driving_context = DrivingContext.MIXED
    elif any(
        term in lower
        for term in (
            "rural",
            "village",
            "farm",
            "broken road",
            "bad road",
            "poor road",
            "pothole",
        )
    ):
        driving_context = DrivingContext.RURAL
    elif any(
        term in lower
        for term in ("city", "urban", "traffic", "office commute", "parking")
    ):
        driving_context = DrivingContext.CITY
    else:
        driving_context = DrivingContext.UNSPECIFIED

    intent = IntentName.GENERAL
    if any(term in lower for term in ("compare", " vs ", "versus", "difference")):
        intent = IntentName.COMPARE
    elif any(term in lower for term in ("recommend", "suggest", "which car", "should i buy", "best car")):
        intent = IntentName.RECOMMEND
    elif any(
        term in lower
        for term in (
            "show",
            "find",
            "list",
            "under",
            "below",
            "between",
            "within",
            "city car",
            "urban car",
            "small car",
        )
    ):
        intent = IntentName.SEARCH
    elif any(term in lower for term in ("price", "mileage", "engine", "feature", "spec", "tell me about")):
        intent = IntentName.DETAILS
    elif driving_context != DrivingContext.UNSPECIFIED:
        intent = IntentName.RECOMMEND

    budget_max = None
    match = re.search(
        r"(?:under|below|within|upto|up to|max(?:imum)?)[^\d]*"
        r"(\d+(?:\.\d+)?)\s*(lakh|lac|l|crore|cr)?\b",
        lower,
    )
    if match:
        budget_max = float(match.group(1))
        if match.group(2) in {"crore", "cr"}:
            budget_max *= 100

    body_type = next(
        (value for value in ("suv", "sedan", "hatchback", "muv") if value in lower),
        None,
    )
    if not body_type and any(term in lower for term in ("city car", "urban car", "small car")):
        body_type = "hatchback"
    fuel_type = next((value.title() for value in ("petrol", "diesel", "cng", "electric") if value in lower), None)
    transmission = next((value.title() for value in ("automatic", "manual") if value in lower), None)
    seats_match = re.search(r"(\d+)\s*(?:seat|seater)", lower)
    seats = int(seats_match.group(1)) if seats_match else None

    fields = [
        field
        for field in ("price", "mileage", "engine", "features", "power", "transmission", "seats")
        if field in lower
    ]
    priorities = [
        priority
        for priority in (
            "family",
            "mileage",
            "fuel efficiency",
            "efficient",
            "performance",
            "comfort",
            "space",
            "highway",
        )
        if priority in lower
    ]
    if driving_context == DrivingContext.CITY:
        priorities.extend(["mileage", "ease of driving"])
    elif driving_context == DrivingContext.RURAL:
        priorities.extend(["practicality", "ground clearance"])
    elif driving_context == DrivingContext.DESERT:
        priorities.extend(["4x4", "off-road capability"])

    return ParsedIntent(
        intent=intent,
        filters=CarFilters(
            budget_max_lakh=budget_max,
            body_type=body_type,
            fuel_type=fuel_type,
            transmission=transmission,
            seats=seats,
        ),
        driving_context=driving_context,
        priorities=list(dict.fromkeys(priorities)),
        requested_fields=fields,
    )
