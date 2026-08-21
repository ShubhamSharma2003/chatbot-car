from __future__ import annotations

from dataclasses import dataclass

from .models import Car, CarFilters, DrivingContext


@dataclass
class RankedCar:
    car: Car
    score: float
    reasons: list[str]
    tradeoffs: list[str]


def rank_cars(
    cars: list[Car],
    filters: CarFilters,
    priorities: list[str],
    driving_context: DrivingContext = DrivingContext.UNSPECIFIED,
    limit: int = 5,
) -> list[RankedCar]:
    normalized = {priority.lower() for priority in priorities}
    ranked: list[RankedCar] = []

    for car in cars:
        score = 50.0
        reasons: list[str] = []
        tradeoffs: list[str] = []

        if filters.budget_max_lakh:
            headroom = filters.budget_max_lakh - car.price_min_lakh
            if headroom >= 0:
                score += min(16, 4 + headroom)
                reasons.append(f"starts ₹{headroom:.1f} lakh below your budget ceiling")
            if car.price_max_lakh > filters.budget_max_lakh:
                tradeoffs.append("higher variants cross the stated budget")

        if any(word in normalized for word in {"mileage", "fuel efficiency", "efficient"}):
            if car.mileage_max_kmpl:
                score += min(16, car.mileage_max_kmpl / 2)
                reasons.append(f"claimed mileage reaches {car.mileage_max_kmpl:g} kmpl")
            else:
                tradeoffs.append("mileage is not available in the catalogue")

        if any(word in normalized for word in {"performance", "power", "highway"}):
            if car.power_max_bhp:
                score += min(16, car.power_max_bhp / 12)
                reasons.append(f"offers up to {car.power_max_bhp:g} bhp")

        if any(word in normalized for word in {"family", "space", "comfort"}):
            if car.seating_capacity and car.seating_capacity >= 5:
                score += 8
                reasons.append(f"has seating for {car.seating_capacity}")
            if car.body_type and car.body_type.lower() in {"suv", "muv"}:
                score += 5

        if filters.transmission and any(
            filters.transmission.lower() in value.lower() for value in car.transmissions
        ):
            score += 7
            reasons.append(f"available with {filters.transmission.lower()} transmission")

        if filters.fuel_type and any(
            filters.fuel_type.lower() in value.lower() for value in car.fuel_types
        ):
            score += 6

        if driving_context == DrivingContext.CITY:
            if car.mileage_max_kmpl:
                score += min(14, car.mileage_max_kmpl / 2)
                reasons.append(
                    f"its claimed mileage of up to {car.mileage_max_kmpl:g} kmpl suits city use"
                )
            if car.body_type and car.body_type.lower() in {"hatchback", "sedan"}:
                score += 7
                reasons.append("its body style is easier to manage in urban traffic")
            if any("automatic" in value.lower() for value in car.transmissions):
                score += 5

        elif driving_context == DrivingContext.RURAL:
            clearance = _ground_clearance(car)
            if clearance and clearance >= 180:
                score += 15
                reasons.append(f"{clearance:g} mm ground clearance helps on rough roads")
            if car.body_type and car.body_type.lower() in {"suv", "muv"}:
                score += 9
                reasons.append("its practical SUV/MUV format suits uneven roads")
            if car.seating_capacity and car.seating_capacity >= 5:
                score += 5

        elif driving_context == DrivingContext.DESERT:
            if is_desert_capable(car):
                score += 30
                reasons.append("a 4WD/AWD variant is available for sand and dunes")
            else:
                score -= 100
                tradeoffs.append("no verified 4WD/AWD variant is stored")

        elif driving_context == DrivingContext.MIXED:
            if car.mileage_max_kmpl:
                score += min(8, car.mileage_max_kmpl / 3)
            if car.body_type and car.body_type.lower() in {"suv", "muv"}:
                score += 6
                reasons.append("balances daily use with extra practicality")

        if not reasons:
            reasons.append("matches the requested catalogue filters")
        if not tradeoffs:
            tradeoffs.append("confirm the preferred variant and on-road price locally")

        ranked.append(RankedCar(car=car, score=score, reasons=reasons, tradeoffs=tradeoffs))

    return sorted(ranked, key=lambda item: (-item.score, item.car.price_min_lakh))[:limit]


def _ground_clearance(car: Car) -> float | None:
    raw = car.specifications.get("Ground Clearance")
    if raw is None:
        return None
    try:
        return float(str(raw).split()[0])
    except (TypeError, ValueError):
        return None


def is_desert_capable(car: Car) -> bool:
    available = car.specifications.get("Available Drive Types", [])
    if isinstance(available, str):
        available = [available]
    drive_values = {str(value).upper() for value in available}
    if car.drive_type:
        drive_values.add(car.drive_type.upper())
    # These two catalogue models expose 4x4 variants even though their base
    # Schema.org record reports the default RWD configuration.
    verified_variant_models = {"Mahindra Thar", "Mahindra Scorpio N"}
    return bool(
        car.body_type
        and car.body_type.lower() == "suv"
        and (
            drive_values.intersection({"4WD", "AWD", "4X4"})
            or car.display_name in verified_variant_models
        )
    )
