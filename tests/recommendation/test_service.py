"""Проверяет сценарий целиком на маленьком выдуманном городе.

Одна прямая улица с запада на восток: A ---- дешёвая парковка ---- дорогая парковка - B
"""

from datetime import datetime, time
from decimal import Decimal

import pytest

from parkly.parking.tariff import Tariff, calculate_parking_cost
from parkly.recommendation.catalog import CatalogParking, make_tariff
from parkly.recommendation.schemas import Point, RecommendationRequest
from parkly.recommendation.service import Area, OutsideArea, RecommendationService
from parkly.routing.engine import LocalRoutingEngine, RoadClass, RoadNetwork, RoadNode, RoadSegment
from parkly.routing.types import LatLon, TravelMode

LAT = 55.75
A = LatLon(LAT, 37.600)
CHEAP = LatLon(LAT, 37.630)
EXPENSIVE = LatLon(LAT, 37.638)
B = LatLon(LAT, 37.640)
AREA = Area(south=55.74, west=37.59, north=55.76, east=37.65)
WEEKDAY = datetime(2026, 12, 17, 12, 0)


class FakeCatalog:
    def __init__(self, parkings: list[CatalogParking]) -> None:
        self.parkings = parkings

    async def nearby(self, point: LatLon, radius_m: float) -> list[CatalogParking]:
        return self.parkings


def parking(number: int, location: LatLon, price: int | None) -> CatalogParking:
    tariffs = (
        [] if price is None else [Tariff(number, "weekday", time(0), time(0), "car", "fixed", base_rate=Decimal(price))]
    )
    return CatalogParking(number, f"Парковка {number}", None, location, 10, tariffs)


@pytest.fixture
def engine() -> LocalRoutingEngine:
    both = frozenset(TravelMode)
    street = RoadSegment("street", "a", "b", (A, B), RoadClass.SECONDARY, both, both)
    return LocalRoutingEngine.from_network(RoadNetwork.create([RoadNode("a", A), RoadNode("b", B)], [street]))


async def recommend(engine: LocalRoutingEngine, parkings: list[CatalogParking], **changes):
    request = RecommendationRequest(
        origin=Point(lat=A.lat, lon=A.lon),
        destination=Point(lat=B.lat, lon=B.lon),
        departure_at=WEEKDAY,
        parking_minutes=60,
        **changes,
    )
    return await RecommendationService(FakeCatalog(parkings), engine, AREA).recommend(request)


async def test_slider_changes_the_first_option(engine):
    parkings = [parking(1, CHEAP, 100), parking(2, EXPENSIVE, 400)]

    cheaper = await recommend(engine, parkings, preference=0)
    faster = await recommend(engine, parkings, preference=100)

    assert cheaper.items[0].parking_id == "1"
    assert faster.items[0].parking_id == "2"


async def test_option_worse_in_time_and_price_is_only_a_backup(engine):
    result = await recommend(engine, [parking(1, CHEAP, 500), parking(2, EXPENSIVE, 400)])

    assert [(item.parking_id, item.is_backup) for item in result.items] == [("2", False), ("1", True)]


async def test_parking_beyond_walking_limit_is_skipped(engine):
    result = await recommend(engine, [parking(1, CHEAP, 100), parking(2, EXPENSIVE, 400)], max_walk_minutes=3)

    assert [item.parking_id for item in result.items] == ["2"]


async def test_parking_outside_the_map_does_not_break_the_search(engine):
    far_away = parking(3, LatLon(55.90, 37.64), 10)

    result = await recommend(engine, [parking(2, EXPENSIVE, 400), far_away])

    assert [item.parking_id for item in result.items] == ["2"]


async def test_destination_outside_the_map_is_reported(engine):
    service = RecommendationService(FakeCatalog([]), engine, AREA)
    request = RecommendationRequest(
        origin=Point(lat=A.lat, lon=A.lon), destination=Point(lat=55.9, lon=37.6), departure_at=WEEKDAY
    )

    with pytest.raises(OutsideArea):
        await service.recommend(request)


async def test_unknown_price_is_not_invented(engine):
    result = await recommend(engine, [parking(1, EXPENSIVE, None)])

    assert result.items == []


async def test_total_is_drive_plus_walk(engine):
    item = (await recommend(engine, [parking(2, EXPENSIVE, 400)])).items[0]

    assert item.total_minutes == pytest.approx(item.drive_minutes + item.walk_minutes, abs=0.1)
    assert item.price_rub == 400


def test_first_half_hour_has_its_own_price():
    tariff = make_tariff(
        1,
        day_type="weekday",
        time_from=time(8),
        time_to=time(21),
        hour_price=None,
        first_minutes=30,
        first_price=100,
        next_hour_price=150,
    )

    # 30 минут за 100 ₽ и ещё полтора часа по 150 ₽
    assert calculate_parking_cost(1, WEEKDAY, WEEKDAY.replace(hour=14), "car", [tariff]) == Decimal("325.00")
