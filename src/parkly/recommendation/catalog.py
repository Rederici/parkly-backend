"""Каталог парковок: отдаёт парковки рядом с точкой.

Два источника с одинаковым методом `nearby`:
- DatabaseParkingCatalog берёт парковки из PostgreSQL;
- FileParkingCatalog читает файл парсера и нужен, когда базы под рукой нет.
"""

import json
from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from parkly.core.database.manager import DBManager
from parkly.parking import models
from parkly.parking.tariff import Tariff
from parkly.routing.engine.geo import haversine_m, offset_m
from parkly.routing.types import LatLon

CAR = "car"
MIDNIGHT = time(0, 0)
LAST_MINUTE = time(23, 59)


@dataclass(frozen=True)
class CatalogParking:
    id: int
    name: str
    address: str | None
    location: LatLon
    capacity: int | None
    tariffs: list[Tariff]


class ParkingCatalog(Protocol):
    async def nearby(self, point: LatLon, radius_m: float) -> list[CatalogParking]:
        """Парковки не дальше radius_m от точки по прямой."""
        ...


class FileParkingCatalog:
    def __init__(self, path: Path) -> None:
        with path.open(encoding="utf-8") as source:
            self._parkings = [_from_record(record) for record in json.load(source)]

    async def nearby(self, point: LatLon, radius_m: float) -> list[CatalogParking]:
        return [parking for parking in self._parkings if haversine_m(parking.location, point) <= radius_m]


class DatabaseParkingCatalog:
    def __init__(self, database: DBManager) -> None:
        self._database = database

    async def nearby(self, point: LatLon, radius_m: float) -> list[CatalogParking]:
        # Сначала база быстро отбирает квадрат вокруг точки, затем обрезаем его до круга.
        south_west = offset_m(point, north_m=-radius_m, east_m=-radius_m)
        north_east = offset_m(point, north_m=radius_m, east_m=radius_m)
        query = (
            select(models.Parking)
            .where(models.Parking.lat.between(south_west.lat, north_east.lat))
            .where(models.Parking.lon.between(south_west.lon, north_east.lon))
            .options(selectinload(models.Parking.tariffs))
        )
        async with self._database.session() as session:
            rows = (await session.scalars(query)).all()
            parkings = [_from_row(row) for row in rows]
        return [parking for parking in parkings if haversine_m(parking.location, point) <= radius_m]


def _from_record(record: dict) -> CatalogParking:
    parking_id = record["global_id"]
    return CatalogParking(
        id=parking_id,
        name=record["name"],
        address=record["address"],
        location=LatLon(lat=record["lat"], lon=record["lon"]),
        capacity=record["capacity"],
        tariffs=[
            make_tariff(
                parking_id,
                day_type=raw["day_type"],
                time_from=time.fromisoformat(raw["time_from"]) if raw["time_from"] else None,
                time_to=time.fromisoformat(raw["time_to"]) if raw["time_to"] else None,
                hour_price=raw["hour_price"],
                first_minutes=raw["first_minutes_number"],
                first_price=raw["first_minutes_price"],
                next_hour_price=raw["rest_of_day_price"],
            )
            for raw in record["tariffs"]
            if raw["vehicle_type"] == CAR
        ],
    )


def _from_row(row: models.Parking) -> CatalogParking:
    return CatalogParking(
        id=row.external_id,
        name=row.name,
        address=row.address,
        location=LatLon(lat=row.lat, lon=row.lon),
        capacity=row.capacity,
        tariffs=[
            make_tariff(
                row.external_id,
                day_type=tariff.day_type.value,
                time_from=tariff.time_from,
                time_to=tariff.time_to,
                hour_price=tariff.hour_price,
                first_minutes=tariff.first_minutes_number,
                first_price=tariff.first_minutes_price,
                next_hour_price=tariff.rest_of_day_price,
            )
            for tariff in row.tariffs
            if tariff.vehicle_type.value == CAR
        ],
    )


def make_tariff(
    parking_id: int,
    *,
    day_type: str,
    time_from: time | None,
    time_to: time | None,
    hour_price: Decimal | float | None,
    first_minutes: int | None,
    first_price: Decimal | float | None,
    next_hour_price: Decimal | float | None,
) -> Tariff:
    """Переводит запись портала открытых данных в тариф нашего калькулятора."""
    start = time_from or MIDNIGHT
    # Портал пишет конец суток как 23:59, для калькулятора это полночь.
    end = MIDNIGHT if time_to in (None, LAST_MINUTE) else time_to

    if hour_price is not None:
        return Tariff(
            parking_id=parking_id,
            day_type=day_type,
            start_time=start,
            end_time=end,
            vehicle_type=CAR,
            pricing_type="fixed",
            base_rate=Decimal(str(hour_price)),
        )

    if first_minutes is None or first_price is None or next_hour_price is None:
        raise ValueError(f"Неполный тариф парковки {parking_id}")

    # «Первые 30 минут — 100 ₽, дальше 150 ₽ в час». Калькулятор ждёт цену часа: 100 ₽ / 0,5 ч = 200 ₽/ч.
    first_hours = Decimal(first_minutes) / Decimal(60)
    return Tariff(
        parking_id=parking_id,
        day_type=day_type,
        start_time=start,
        end_time=end,
        vehicle_type=CAR,
        pricing_type="progressive",
        first_hours_num=first_hours,
        first_hours_price=Decimal(str(first_price)) / first_hours,
        following_hours_price=Decimal(str(next_hour_price)),
    )
