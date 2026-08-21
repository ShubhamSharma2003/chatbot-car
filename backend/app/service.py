from __future__ import annotations

from typing import Any

from .llm import LLMService
from .models import (
    Car,
    ChatRequest,
    ChatResponse,
    IntentName,
    ParsedIntent,
    SourceLink,
)
from .recommendation import is_desert_capable, rank_cars
from .repository import CarRepository


class ChatService:
    def __init__(self, repository: CarRepository, llm: LLMService):
        self.repository = repository
        self.llm = llm

    async def respond(self, request: ChatRequest) -> ChatResponse:
        try:
            intent = await self.llm.parse_intent(request.message, request.history)
        except Exception:
            from .llm import heuristic_intent

            intent = heuristic_intent(request.message)

        # The deterministic parser cannot reliably identify arbitrary model names.
        # Resolve them against the catalogue before executing a tool.
        if not intent.car_names:
            intent.car_names = await self._names_mentioned(request.message)

        cars, context = await self._execute(intent)

        answer = None
        used_llm = False
        if cars or intent.intent == IntentName.GENERAL:
            try:
                answer = await self.llm.grounded_answer(
                    request.message,
                    request.history,
                    intent,
                    context,
                )
                used_llm = bool(answer)
            except Exception:
                answer = None

        if not answer:
            answer = self._fallback_answer(intent, cars, context)

        sources = [
            SourceLink(
                label=car.display_name,
                url=car.source_url,
                scraped_at=car.scraped_at,
            )
            for car in cars
        ]
        return ChatResponse(
            answer=answer,
            intent=intent.intent,
            cars=cars,
            sources=sources,
            used_llm=used_llm,
        )

    async def _names_mentioned(self, message: str) -> list[str]:
        lower = message.lower()
        cars = await self.repository.all()
        return [
            car.display_name
            for car in cars
            if car.model.lower() in lower or car.display_name.lower() in lower
        ]

    async def _execute(
        self, intent: ParsedIntent
    ) -> tuple[list[Car], dict[str, Any]]:
        if intent.intent == IntentName.COMPARE:
            cars = await self.repository.find_many(intent.car_names)
            return cars, {"comparison": [car.compact() for car in cars]}

        if intent.intent == IntentName.DETAILS:
            cars = await self.repository.find_many(intent.car_names)
            if not cars and intent.filters != intent.filters.__class__():
                cars = await self.repository.search(intent.filters)
            return cars[:5], {"cars": [car.compact() for car in cars[:5]]}

        if intent.intent in {IntentName.SEARCH, IntentName.RECOMMEND}:
            cars = await self.repository.search(intent.filters)
            if intent.driving_context.value == "desert":
                cars = [car for car in cars if is_desert_capable(car)]
            if (
                intent.intent == IntentName.RECOMMEND
                or intent.driving_context.value != "unspecified"
            ):
                ranked = rank_cars(
                    cars,
                    intent.filters,
                    intent.priorities,
                    intent.driving_context,
                )
                selected = [item.car for item in ranked]
                return selected, {
                    "driving_context": intent.driving_context.value,
                    "recommendations": [
                        {
                            "car": item.car.compact(),
                            "score": round(item.score, 1),
                            "reasons": item.reasons,
                            "tradeoffs": item.tradeoffs,
                        }
                        for item in ranked
                    ]
                }
            return cars[:8], {"matches": [car.compact() for car in cars[:8]]}

        return [], {
            "message": (
                "No catalogue tool was required. Introduce the assistant and offer "
                "search, comparison, specification, pricing, and recommendation help."
            )
        }

    @staticmethod
    def _fallback_answer(
        intent: ParsedIntent, cars: list[Car], context: dict[str, Any]
    ) -> str:
        if intent.intent == IntentName.GENERAL:
            return (
                "I can help you search the catalogue, compare cars side by side, "
                "check ex-showroom prices and specifications, or shortlist a car "
                "for your budget. What matters most to you?"
            )
        if not cars:
            return (
                "I couldn’t find a matching car in the current 20-car catalogue. "
                "Try changing the budget, body type, fuel type, or transmission."
            )
        if intent.intent == IntentName.COMPARE:
            if len(cars) < 2:
                return "I found only one of the requested cars. Please name two catalogue cars to compare."
            lines = ["Here’s a grounded side-by-side comparison:"]
            for car in cars:
                lines.append(
                    f"• {car.display_name}: ₹{car.price_min_lakh:g}–{car.price_max_lakh:g} lakh; "
                    f"{'/'.join(car.fuel_types) or 'fuel not listed'}; "
                    f"{'/'.join(car.transmissions) or 'transmission not listed'}; "
                    f"mileage up to {car.mileage_max_kmpl:g} kmpl."
                    if car.mileage_max_kmpl
                    else f"• {car.display_name}: ₹{car.price_min_lakh:g}–{car.price_max_lakh:g} lakh."
                )
            return "\n".join(lines)
        if intent.intent == IntentName.RECOMMEND or context.get("recommendations"):
            recs = context.get("recommendations", [])
            if not recs:
                return (
                    "I couldn’t find a suitable car for that driving environment "
                    "within the current catalogue and budget. For desert or serious "
                    "off-road use, I will only suggest a verified 4WD/AWD SUV."
                )
            lines = ["My shortlist from the available catalogue:"]
            for index, item in enumerate(recs[:3], start=1):
                car = item["car"]
                lines.append(
                    f"{index}. {car['name']} — {'; '.join(item['reasons'][:2])}. "
                    f"Trade-off: {item['tradeoffs'][0]}."
                )
            lines.append("Treat this as a shortlist and test-drive your final choices.")
            return "\n".join(lines)

        lines = [
            f"{car.display_name} — ₹{car.price_min_lakh:g}–{car.price_max_lakh:g} lakh"
            for car in cars[:6]
        ]
        return "Here are the matching ex-showroom price ranges:\n" + "\n".join(
            f"• {line}" for line in lines
        )
