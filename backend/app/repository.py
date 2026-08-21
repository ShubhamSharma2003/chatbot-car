from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz, process

from .models import Car, CarFilters


logger = logging.getLogger(__name__)


class CarRepository(ABC):
    @abstractmethod
    async def all(self) -> list[Car]:
        raise NotImplementedError

    async def search(self, filters: CarFilters) -> list[Car]:
        cars = await self.all()
        result: list[Car] = []
        for car in cars:
            if filters.budget_min_lakh is not None and car.price_max_lakh < filters.budget_min_lakh:
                continue
            if filters.budget_max_lakh is not None and car.price_min_lakh > filters.budget_max_lakh:
                continue
            if filters.brand and filters.brand.lower() not in car.brand.lower():
                continue
            if filters.body_type and (
                not car.body_type
                or filters.body_type.lower() not in car.body_type.lower()
            ):
                continue
            if filters.fuel_type and not any(
                filters.fuel_type.lower() in fuel.lower() for fuel in car.fuel_types
            ):
                continue
            if filters.transmission and not any(
                filters.transmission.lower() in transmission.lower()
                for transmission in car.transmissions
            ):
                continue
            if filters.seats and car.seating_capacity != filters.seats:
                continue
            result.append(car)
        return sorted(result, key=lambda item: (item.price_min_lakh, item.display_name))

    async def find_by_name(self, name: str) -> Car | None:
        cars = await self.all()
        if not cars:
            return None
        names = {car.display_name: car for car in cars}
        names.update({car.model: car for car in cars})
        match = process.extractOne(name, names.keys(), scorer=fuzz.WRatio, score_cutoff=55)
        return names[match[0]] if match else None

    async def find_many(self, names: list[str]) -> list[Car]:
        found: list[Car] = []
        seen: set[str] = set()
        for name in names:
            car = await self.find_by_name(name)
            if car and car.slug not in seen:
                seen.add(car.slug)
                found.append(car)
        return found


class LocalCarRepository(CarRepository):
    def __init__(self, data_path: Path):
        self.data_path = data_path
        self._cars: list[Car] | None = None

    async def all(self) -> list[Car]:
        if self._cars is None:
            data = json.loads(self.data_path.read_text(encoding="utf-8"))
            self._cars = [Car.model_validate(item) for item in data]
        return list(self._cars)


class SupabaseCarRepository(CarRepository):
    def __init__(self, url: str, service_key: str):
        from supabase import create_client

        self.client = create_client(url, service_key)

    async def all(self) -> list[Car]:
        response = self.client.table("cars").select("*").order("price_min_lakh").execute()
        return [Car.model_validate(row) for row in response.data]

    async def upsert(self, cars: list[Car]) -> int:
        rows: list[dict[str, Any]] = []
        for car in cars:
            row = car.model_dump(mode="json", exclude={"id"})
            rows.append(row)
        response = (
            self.client.table("cars")
            .upsert(rows, on_conflict="slug")
            .execute()
        )
        return len(response.data)


class ResilientCarRepository(CarRepository):
    """Use Supabase when ready, otherwise keep the assessment demo functional.

    Supabase becomes the source of truth as soon as it returns at least one car.
    Missing schema, invalid table configuration, or an empty catalogue falls back
    to the bundled records instead of turning a valid customer query into an empty
    result.
    """

    def __init__(
        self,
        primary: CarRepository,
        fallback: CarRepository,
    ):
        self.primary = primary
        self.fallback = fallback
        self.last_source = "supabase"
        self.last_error: str | None = None

    async def all(self) -> list[Car]:
        try:
            cars = await self.primary.all()
            if cars:
                self.last_source = "supabase"
                self.last_error = None
                return cars
            self.last_error = "Supabase cars table is empty"
            logger.warning("%s; using bundled catalogue", self.last_error)
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Supabase catalogue unavailable; using bundled data: %s", exc)

        self.last_source = "local"
        return await self.fallback.all()
