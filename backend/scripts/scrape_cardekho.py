"""One-time CarDekho ingestion.

The script reads the public homepage, selects up to 20 launched cars visible in
the "most searched cars" area, follows their public detail pages, and parses
Schema.org JSON-LD plus the page's published feature lists.

Usage:
    python -m scripts.scrape_cardekho --limit 20
    python -m scripts.scrape_cardekho --limit 20 --sync
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings
from app.models import Car
from app.repository import SupabaseCarRepository


BASE_URL = "https://www.cardekho.com"
HOME_URL = f"{BASE_URL}/"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "scraped_cars.json"
USER_AGENT = (
    "MotoraAssessmentBot/1.0 (+local educational assessment; "
    "public pages only; one-time catalogue ingestion)"
)

# Used only if a homepage markup change prevents section extraction. Every entry
# is a launched car displayed on the homepage at the time this project was built.
VISIBLE_HOMEPAGE_FALLBACK = [
    ("Maruti Suzuki Brezza", "/maruti/brezza"),
    ("Tata Punch", "/tata/punch"),
    ("Tata Sierra", "/tata/sierra"),
    ("Mahindra Scorpio N", "/mahindra/scorpio-n"),
    ("Maruti Suzuki FRONX", "/maruti/fronx"),
    ("Mahindra Thar", "/mahindra/thar"),
    ("Mahindra Scorpio", "/mahindra/scorpio"),
    ("Tata Nexon", "/tata/nexon"),
    ("Hyundai Creta", "/hyundai/creta"),
    ("Kia Seltos", "/kia/seltos"),
    ("Maruti Suzuki Swift", "/maruti/swift"),
    ("Maruti Suzuki Baleno", "/maruti/baleno"),
    ("Tata Tiago", "/tata/tiago"),
    ("Hyundai i20", "/hyundai/i20"),
    ("Maruti Suzuki Wagon R", "/maruti/wagon-r"),
    ("Maruti Suzuki Alto K10", "/maruti/alto-k10"),
    ("Maruti Suzuki Dzire", "/maruti/dzire"),
    ("Hyundai Aura", "/hyundai/aura"),
    ("Hyundai Verna", "/hyundai/verna"),
    ("Volkswagen Virtus", "/volkswagen/virtus"),
]


def _walk_json(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_json(child)


def _json_ld(soup: BeautifulSoup) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for script in soup.select('script[type="application/ld+json"]'):
        raw = script.string or script.get_text()
        if not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        nodes.extend(_walk_json(parsed))
    return nodes


def _numbers(value: Any) -> list[float]:
    if value is None:
        return []
    return [float(item) for item in re.findall(r"\d+(?:\.\d+)?", str(value))]


def _range(values: Iterable[float]) -> tuple[float | None, float | None]:
    cleaned = [float(value) for value in values if value is not None]
    return (min(cleaned), max(cleaned)) if cleaned else (None, None)


def _first_image(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        return _first_image(value[0])
    if isinstance(value, dict):
        return value.get("url") or value.get("contentUrl")
    return None


def _brand(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("name") or "")
    return ""


def _parse_features(html: str) -> list[str]:
    features: list[str] = []
    # These arrays are published in the page's hydrated variant catalogue.
    for raw in re.findall(r'"keyFeaturesList":(\[[^\]]*\])', html):
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for item in items:
            cleaned = BeautifulSoup(str(item), "html.parser").get_text(" ", strip=True)
            if cleaned and cleaned not in features:
                features.append(cleaned)
    return features[:18]


def _parse_variants(
    nodes: list[dict[str, Any]], display_name: str, model_name: str, source_url: str
) -> tuple[list[float], dict[str, list[float]], set[str], set[str], dict[str, str]]:
    prices: list[float] = []
    metrics: dict[str, list[float]] = {
        "engine": [],
        "power": [],
        "mileage": [],
        "seats": [],
    }
    fuels: set[str] = set()
    transmissions: set[str] = set()
    specifications: dict[str, str] = {}

    source_model_slug = urlparse(source_url).path.rstrip("/").split("/")[-1].lower()
    model_pattern = re.compile(rf"\b{re.escape(model_name.lower())}\b")

    for node in nodes:
        if node.get("@type") != "Product":
            continue
        name = str(node.get("name") or "")
        offer = node.get("offers") or {}
        offer_url = str(offer.get("url") or node.get("url") or "").lower()
        url_matches = (
            source_model_slug
            and source_model_slug.replace("-", "_") in offer_url.replace("-", "_")
        )
        if not name or (not model_pattern.search(name.lower()) and not url_matches):
            continue
        price = _numbers(offer.get("price"))
        if price:
            prices.append(price[0] / 100000)
        for prop in node.get("additionalProperty") or []:
            prop_name = str(prop.get("name") or "").strip()
            raw_value = prop.get("value")
            if not prop_name or raw_value is None:
                continue
            specifications.setdefault(prop_name, str(raw_value))
            lowered = prop_name.lower()
            values = _numbers(raw_value)
            if "engine" in lowered:
                metrics["engine"].extend(values)
            elif "power" in lowered:
                metrics["power"].extend(values)
            elif "mileage" in lowered and "kmpl" in str(prop.get("unitCode", "")).lower():
                metrics["mileage"].extend(values)
            elif "seating" in lowered:
                metrics["seats"].extend(values)
            elif "fuel" in lowered:
                fuels.update(part.strip() for part in str(raw_value).split("/") if part.strip())
            elif "transmission" in lowered:
                transmissions.add(str(raw_value).strip())

    return prices, metrics, fuels, transmissions, specifications


def parse_detail(html: str, source_url: str) -> Car:
    soup = BeautifulSoup(html, "html.parser")
    nodes = _json_ld(soup)
    car_nodes = [node for node in nodes if node.get("@type") == "Car"]
    if not car_nodes:
        raise ValueError(f"No Schema.org Car record found at {source_url}")
    primary = max(car_nodes, key=lambda node: len(node.keys()))

    display_name = str(primary.get("name") or "").strip()
    model = str(primary.get("model") or display_name).strip()
    brand = _brand(primary.get("brand")) or display_name.replace(model, "").strip()
    if not display_name:
        raise ValueError(f"Car name missing at {source_url}")

    prices, metrics, variant_fuels, variant_transmissions, specifications = (
        _parse_variants(nodes, display_name, model, source_url)
    )
    base_offer = primary.get("offers") or {}
    base_price = _numbers(base_offer.get("price"))
    if base_price:
        prices.append(base_price[0] / 100000)

    # AggregateOffer on the main model is the most direct price range.
    for node in nodes:
        offers = node.get("offers") or {}
        if offers.get("@type") != "AggregateOffer":
            continue
        if str(node.get("name", "")).lower() != display_name.lower():
            continue
        low = _numbers(offers.get("lowPrice"))
        high = _numbers(offers.get("highPrice"))
        if low:
            prices.append(low[0] / 100000)
        if high:
            prices.append(high[0] / 100000)

    fuel_types = {
        str(item.get("name") if isinstance(item, dict) else item).strip()
        for item in primary.get("fueltype") or []
    }
    fuel_types.update(variant_fuels)
    fuel_types.discard("")

    transmissions = primary.get("vehicleTransmission") or []
    if isinstance(transmissions, str):
        transmissions = [transmissions]
    transmission_values = {str(item).strip() for item in transmissions}
    transmission_values.update(variant_transmissions)
    transmission_values.discard("")

    engines = list(metrics["engine"])
    powers = list(metrics["power"])
    for engine in primary.get("vehicleEngine") or []:
        engines.extend(_numbers((engine.get("engineDisplacement") or {}).get("value")))
        engine_power = _numbers((engine.get("enginePower") or {}).get("value"))
        if engine_power:
            powers.append(engine_power[0])

    mileage_values = list(metrics["mileage"])
    for mileage in primary.get("fuelEfficiency") or []:
        if "kmpl" in str(mileage.get("name", "")).lower():
            mileage_values.extend(_numbers(mileage.get("name")))

    seats_values = list(metrics["seats"])
    seats_values.extend(_numbers(primary.get("vehicleSeatingCapacity")))
    engine_min, engine_max = _range(engines)
    power_min, power_max = _range(powers)
    mileage_min, mileage_max = _range(mileage_values)

    price_min, price_max = _range(prices)
    if price_min is None or price_max is None:
        raise ValueError(f"Price range missing at {source_url}")

    description = str(
        primary.get("Description") or primary.get("description") or ""
    ).strip()
    description = BeautifulSoup(description, "html.parser").get_text(" ", strip=True)
    raw_drive = primary.get("driveWheelConfiguration")
    if isinstance(raw_drive, list):
        raw_drive = raw_drive[0] if raw_drive else None
    drive_text = str(raw_drive or "")
    drive_type = next(
        (
            label
            for needle, label in (
                ("FrontWheel", "FWD"),
                ("RearWheel", "RWD"),
                ("AllWheel", "AWD"),
                ("FourWheel", "4WD"),
            )
            if needle.lower() in drive_text.lower()
        ),
        drive_text.strip() or None,
    )
    if drive_type:
        specifications.setdefault("Drive Type", drive_type)
    airbags = primary.get("numberOfAirbags")
    if airbags:
        specifications.setdefault("Airbags", str(airbags))

    slug_parts = [part for part in urlparse(source_url).path.split("/") if part]
    slug = "-".join(slug_parts[-2:]).lower()
    return Car(
        slug=slug,
        brand=brand,
        model=model,
        display_name=display_name,
        body_type=str(primary.get("bodyType") or "").upper() or None,
        price_min_lakh=round(price_min, 2),
        price_max_lakh=round(price_max, 2),
        fuel_types=sorted(fuel_types),
        transmissions=sorted(transmission_values),
        seating_capacity=int(max(seats_values)) if seats_values else None,
        engine_min_cc=int(engine_min) if engine_min is not None else None,
        engine_max_cc=int(engine_max) if engine_max is not None else None,
        mileage_min_kmpl=round(mileage_min, 2) if mileage_min is not None else None,
        mileage_max_kmpl=round(mileage_max, 2) if mileage_max is not None else None,
        power_min_bhp=round(power_min, 2) if power_min is not None else None,
        power_max_bhp=round(power_max, 2) if power_max is not None else None,
        drive_type=drive_type,
        features=_parse_features(html),
        specifications=specifications,
        summary=description,
        image_url=_first_image(primary.get("image")),
        source_url=source_url,
        scraped_at=datetime.now(timezone.utc),
    )


def select_homepage_cars(html: str, limit: int) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find(
        lambda tag: tag.name in {"h2", "h3"}
        and "most searched cars" in tag.get_text(" ", strip=True).lower()
    )
    if not heading:
        return VISIBLE_HOMEPAGE_FALLBACK[:limit]

    container = heading.parent
    # Walk upwards until the section contains a useful set of model links but
    # stop before selecting the entire page.
    while container.parent and len(container.find_all("a")) < limit:
        container = container.parent
        if container.name == "body":
            break

    selected: list[tuple[str, str]] = []
    seen: set[str] = set()
    for anchor in container.find_all("a", href=True):
        href = str(anchor["href"])
        text = anchor.get_text(" ", strip=True)
        path = urlparse(href).path
        parts = [part for part in path.split("/") if part]
        if (
            len(parts) != 2
            or not text
            or text.lower().startswith(("view ", "all ", "compare"))
            or path in seen
        ):
            continue
        seen.add(path)
        selected.append((text, path))
        if len(selected) >= limit:
            break

    return selected if len(selected) >= min(5, limit) else VISIBLE_HOMEPAGE_FALLBACK[:limit]


async def scrape(limit: int) -> list[Car]:
    limits = httpx.Limits(max_connections=3, max_keepalive_connections=2)
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en;q=0.8"},
        timeout=30,
        follow_redirects=True,
        limits=limits,
    ) as client:
        homepage = await client.get(HOME_URL)
        homepage.raise_for_status()
        selected = select_homepage_cars(homepage.text, limit)
        print(f"Selected {len(selected)} homepage cars.")

        cars: list[Car] = []
        for index, (name, path) in enumerate(selected, start=1):
            url = urljoin(BASE_URL, path)
            try:
                response = await client.get(url)
                response.raise_for_status()
                car = parse_detail(response.text, str(response.url))
                cars.append(car)
                print(f"[{index}/{len(selected)}] {car.display_name}")
            except Exception as exc:
                print(f"[{index}/{len(selected)}] skipped {name}: {exc}", file=sys.stderr)
            await asyncio.sleep(0.45)
        return cars


async def run(args: argparse.Namespace) -> None:
    cars = await scrape(args.limit)
    if not cars:
        raise SystemExit("No car records were collected.")

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            [car.model_dump(mode="json") for car in cars],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(cars)} records to {output}")

    if args.sync:
        settings = get_settings()
        if not settings.has_supabase:
            raise SystemExit(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for --sync."
            )
        repository = SupabaseCarRepository(
            settings.supabase_url or "",
            settings.supabase_service_role_key or "",
        )
        count = await repository.upsert(cars)
        print(f"Upserted {count} records into Supabase.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, choices=range(1, 21))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--sync", action="store_true")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
