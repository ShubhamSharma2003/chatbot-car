from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .dependencies import get_chat_service, get_repository
from .models import Car, CarFilters, ChatRequest, ChatResponse, CompareRequest
from .repository import CarRepository, ResilientCarRepository
from .service import ChatService


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Grounded car search, comparison, and recommendation API.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health(
    repository: CarRepository = Depends(get_repository),
) -> dict[str, object]:
    cars = await repository.all()
    active_source = (
        repository.last_source
        if isinstance(repository, ResilientCarRepository)
        else ("supabase" if settings.has_supabase and not settings.use_local_data else "local")
    )
    return {
        "status": "ok",
        "catalogue_source": active_source,
        "catalogue_records": len(cars),
        "supabase_configured": settings.has_supabase,
        "openai": settings.has_openai,
        "model": settings.openai_model,
    }


@app.get("/api/cars", response_model=list[Car])
async def list_cars(
    budget_max_lakh: float | None = Query(default=None, ge=0),
    brand: str | None = None,
    body_type: str | None = None,
    fuel_type: str | None = None,
    transmission: str | None = None,
    seats: int | None = Query(default=None, ge=2, le=12),
    repository: CarRepository = Depends(get_repository),
) -> list[Car]:
    return await repository.search(
        CarFilters(
            budget_max_lakh=budget_max_lakh,
            brand=brand,
            body_type=body_type,
            fuel_type=fuel_type,
            transmission=transmission,
            seats=seats,
        )
    )


@app.get("/api/cars/{name}", response_model=Car)
async def car_details(
    name: str,
    repository: CarRepository = Depends(get_repository),
) -> Car:
    car = await repository.find_by_name(name)
    if not car:
        raise HTTPException(status_code=404, detail="Car not found")
    return car


@app.post("/api/compare", response_model=list[Car])
async def compare_cars(
    request: CompareRequest,
    repository: CarRepository = Depends(get_repository),
) -> list[Car]:
    cars = await repository.find_many(request.car_names)
    if len(cars) < 2:
        raise HTTPException(status_code=404, detail="At least two matching cars are required")
    return cars


@app.post("/api/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    return await service.respond(request)
