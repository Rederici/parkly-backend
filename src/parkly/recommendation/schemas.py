"""Что страница присылает и что получает в ответ."""

from datetime import datetime

from pydantic import BaseModel, Field

from parkly.geo.schemas import Point


class RecommendationRequest(BaseModel):
    origin: Point = Field(description="Откуда едем (точка A)")
    destination: Point = Field(description="Куда нужно попасть (точка B)")
    departure_at: datetime = Field(description="Когда выезжаем, московское время")
    parking_minutes: int = Field(default=120, ge=15, le=7 * 24 * 60, description="Сколько простоит машина")
    max_walk_minutes: int = Field(default=10, ge=1, le=60, description="Сколько готовы идти пешком")
    preference: int = Field(default=50, ge=0, le=100, description="Ползунок: 0 — дешевле, 100 — быстрее")


class Recommendation(BaseModel):
    parking_id: str
    name: str
    address: str | None
    point: Point
    capacity: int | None = Field(description="Всего мест. Сколько свободно, источники не сообщают")
    drive_minutes: float
    walk_minutes: float
    total_minutes: float
    price_rub: float
    is_backup: bool = Field(description="Запасной вариант на случай, если в лучших не будет мест")
    drive_route: list[Point] = Field(description="Линия маршрута на машине до парковки")
    walk_route: list[Point] = Field(description="Линия пешего пути от парковки до цели")


class MapArea(BaseModel):
    """Границы загруженной карты дорог."""

    south: float
    west: float
    north: float
    east: float


class RecommendationResponse(BaseModel):
    items: list[Recommendation] = Field(description="Лучшие варианты, первый — рекомендуемый")
    checked_parkings: int = Field(description="Сколько парковок сравнили")
    notes: list[str] = Field(description="Чего расчёт не учитывает")
