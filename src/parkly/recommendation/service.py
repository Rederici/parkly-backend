"""Главный сценарий Parkly: где оставить машину, чтобы попасть из A в B.

Здесь нет своих алгоритмов. Сервис по шагам вызывает готовые модули:
каталог парковок, движок маршрутов, калькулятор цены и ранжирование.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from parkly.parking.ranking import ParkingCandidate, rank_faster, rank_with_preferences
from parkly.parking.schemas import Parking, ParkingPoint
from parkly.parking.tariff import calculate_parking_cost
from parkly.recommendation.catalog import CAR, CatalogParking, ParkingCatalog
from parkly.recommendation.schemas import Point, Recommendation, RecommendationRequest, RecommendationResponse
from parkly.routing.ports import NearbyEngine
from parkly.routing.types import LatLon, Polyline, TravelCost, TravelMode

WALKING_SPEED_M_PER_MIN = 5_000 / 60
MAX_RESULTS = 5
MIN_RESULTS = 3
NOTES = [
    "Время на машине посчитано без пробок и без запретов поворота.",
    "Свободные места неизвестны: открытые источники их не публикуют.",
    "Цена ориентировочная: без праздников, льгот и абонементов.",
]


@dataclass(frozen=True)
class Area:
    """Прямоугольник, для которого загружена карта дорог."""

    south: float
    west: float
    north: float
    east: float

    def contains(self, point: LatLon) -> bool:
        return self.south <= point.lat <= self.north and self.west <= point.lon <= self.east


class OutsideArea(Exception):
    """Точка за пределами загруженной карты."""


class RecommendationService:
    def __init__(self, catalog: ParkingCatalog, engine: NearbyEngine, area: Area) -> None:
        self._catalog = catalog
        self._engine = engine
        self._area = area

    async def recommend(self, request: RecommendationRequest) -> RecommendationResponse:
        origin = LatLon(request.origin.lat, request.origin.lon)
        destination = LatLon(request.destination.lat, request.destination.lon)

        if not (self._area.contains(origin) and self._area.contains(destination)):
            raise OutsideArea

        # 1. Парковки в круге, который можно пройти за отведённое время.
        radius_m = request.max_walk_minutes * WALKING_SPEED_M_PER_MIN
        nearby = [p for p in await self._catalog.nearby(destination, radius_m) if self._area.contains(p.location)]

        # 2. Отбор по пешей доступности: поиск идёт от цели по улицам и останавливается на лимите времени.
        walk_limit = timedelta(minutes=request.max_walk_minutes)
        walking = await self._engine.within(destination, [p.location for p in nearby], walk_limit, TravelMode.WALKING)
        reachable = [parking for parking in nearby if parking.location in walking]

        # 3. Время на машине от A до каждой оставшейся парковки.
        driving = await self._drive_costs(origin, reachable)

        # 4. Цена стоянки с момента приезда.
        candidates = [
            _candidate(parking, driving[parking.location], walking[parking.location], request)
            for parking in reachable
            if parking.location in driving
        ]

        # 5. Оставляем варианты, которые никто не обгоняет сразу по времени и цене, и сортируем по ползунку.
        best = _distinct(rank_with_preferences(candidates, request.preference))[:MAX_RESULTS]

        # 6. Свободны ли места, мы не знаем, поэтому добавляем запасные парковки, самые быстрые из оставшихся.
        backups = _distinct(rank_faster(_with_price(candidates)), shown=best)[: max(0, MIN_RESULTS - len(best))]

        # 7. Линии маршрутов нужны только для показанных вариантов.
        items = [await self._with_routes(candidate, origin, destination, is_backup=False) for candidate in best]
        items += [await self._with_routes(candidate, origin, destination, is_backup=True) for candidate in backups]
        return RecommendationResponse(items=items, checked_parkings=len(candidates), notes=NOTES)

    async def _drive_costs(self, origin: LatLon, parkings: list[CatalogParking]) -> dict[LatLon, TravelCost]:
        """Время на машине до всех парковок за один проход Дейкстры вместо отдельного маршрута к каждой."""
        if not parkings:
            return {}
        locations = [parking.location for parking in parkings]
        matrix = await self._engine.matrix([origin], locations, TravelMode.DRIVING)
        costs = {location: matrix.cost(origin, location) for location in locations}
        return {location: cost for location, cost in costs.items() if cost is not None}

    async def _with_routes(
        self, candidate: ParkingCandidate, origin: LatLon, destination: LatLon, *, is_backup: bool
    ) -> Recommendation:
        # В ранжирование попадают только варианты с известными временем и ценой
        assert candidate.driving and candidate.walking and candidate.total_time
        assert candidate.parking_cost_rub is not None
        parking = candidate.parking
        location = LatLon(parking.point.lat, parking.point.lon)
        drive = await self._engine.route(origin, location, TravelMode.DRIVING)
        walk = await self._engine.route(location, destination, TravelMode.WALKING)
        return Recommendation(
            parking_id=parking.id,
            name=parking.name,
            address=parking.address,
            point=Point(lat=location.lat, lon=location.lon),
            capacity=parking.capacity,
            drive_minutes=_minutes(candidate.driving.duration),
            walk_minutes=_minutes(candidate.walking.duration),
            total_minutes=_minutes(candidate.total_time),
            price_rub=float(candidate.parking_cost_rub),
            is_backup=is_backup,
            drive_route=_points(drive.geometry),
            walk_route=_points(walk.geometry),
        )


def _candidate(
    parking: CatalogParking, driving: TravelCost, walking: TravelCost, request: RecommendationRequest
) -> ParkingCandidate:
    arrival = request.departure_at + driving.duration
    return ParkingCandidate(
        parking=Parking(
            id=str(parking.id),
            name=parking.name,
            address=parking.address,
            point=ParkingPoint(lat=parking.location.lat, lon=parking.location.lon),
            capacity=parking.capacity,
        ),
        driving=driving,
        walking=walking,
        parking_cost_rub=_price(parking, arrival, request.parking_minutes),
        road_cost_rub=Decimal(0),  # топливо и платные дороги пока не считаем
    )


def _price(parking: CatalogParking, arrival: datetime, minutes: int) -> Decimal | None:
    """Цена стоянки или None, если подходящего тарифа нет. Неизвестную цену не выдумываем.

    Время приезда всё равно приблизительное, поэтому округляем его до 15 минут.
    Иначе одинаковые парковки отличались бы на пару рублей из-за минуты в пути.
    """
    start = arrival.replace(tzinfo=None, minute=arrival.minute // 15 * 15, second=0, microsecond=0)
    try:
        return calculate_parking_cost(parking.id, start, start + timedelta(minutes=minutes), CAR, parking.tariffs)
    except ValueError:
        return None


def _with_price(candidates: list[ParkingCandidate]) -> list[ParkingCandidate]:
    return [candidate for candidate in candidates if candidate.parking_cost_rub is not None]


def _distinct(candidates: list[ParkingCandidate], shown: Sequence[ParkingCandidate] = ()) -> list[ParkingCandidate]:
    """Убирает повторы: на одном адресе часто записано несколько парковок подряд."""
    seen = {candidate.parking.address or candidate.parking.id for candidate in shown}
    result = []
    for candidate in candidates:
        address = candidate.parking.address or candidate.parking.id
        if address not in seen:
            seen.add(address)
            result.append(candidate)
    return result


def _minutes(duration: timedelta) -> float:
    return round(duration.total_seconds() / 60, 1)


def _points(line: Polyline) -> list[Point]:
    return [Point(lat=point.lat, lon=point.lon) for point in line]
