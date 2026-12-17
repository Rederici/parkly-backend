"""Тесты для проверки сортировки парковок по времени и стоимости"""

import random
from datetime import datetime, timedelta
from decimal import Decimal
from statistics import median
from time import perf_counter

import pytest

from parkly.parking.ranking import (
    ParkingCandidate,
    find_pareto_front,
    rank_candidates,
    rank_cheaper,
    rank_faster,
    rank_with_preferences,
)
from parkly.parking.schemas import Parking, ParkingPoint
from parkly.parking.tariff import build_demo_tariffs, calculate_parking_cost
from parkly.routing.types import LatLon, TravelCost


def candidate(
    id: str,
    *,
    drive: int | None, #время на машине в минутах
    walk: int | None, # время пешком в минутах
    parking: str | None, # стоимость стоянки в рублях
    road: str | None = "0", # расходы на дорогу
    available: bool | None = None, # известно ли, есть ли свободные места
    lat: float = 55.75, # координаты парковки
    lon: float = 37.62,
) -> ParkingCandidate:

    # cоздаём тестовый маршрут с указанным временем и условным расстоянием 1000 м,
    # если время неизвестно, возвращаем None
    def route(minutes: int | None) -> TravelCost | None:
        return None if minutes is None else TravelCost(timedelta(minutes=minutes), 1000.0)

    # создаем тестовую парковку с координатами, маршрутами, стоимостью и информацией о свободных местах
    return ParkingCandidate(
        parking=Parking(id=id, name=f"Парковка {id}", point=ParkingPoint(lat=lat, lon=lon)),
        driving=route(drive),
        walking=route(walk),
        parking_cost_rub=None if parking is None else Decimal(parking),
        road_cost_rub=None if road is None else Decimal(road),
        has_available_spaces=available,
    )

# получаем список ID парковок, чтобы проверять их порядок в тестах
def ids(items: list[ParkingCandidate]) -> list[str]:
    return [item.parking.id for item in items]


def pareto_oracle(
    candidates: list[ParkingCandidate],
) -> list[ParkingCandidate]:
    """Находит множество Парето полным перебором."""

    valid = [
        c for c in candidates
        if c.has_available_spaces is not False
        and c.total_time is not None
        and c.total_cost_rub is not None
    ]

    result = []

    for a in valid:
        dominated = False

        for b in valid:
            if (
                b.total_time <= a.total_time
                and b.total_cost_rub <= a.total_cost_rub
                and (
                    b.total_time < a.total_time
                    or b.total_cost_rub < a.total_cost_rub
                )
            ):
                dominated = True
                break

        if not dominated:
            result.append(a)

    return sorted(
        result,
        key=lambda c: (c.total_time, c.total_cost_rub, c.parking.id),
    )


# создаём три тестовые парковки с разным временем и стоимостью, чтобы использовать их в нескольких тестах
@pytest.fixture
def seed() -> list[ParkingCandidate]:
    # A: 20 минут / 300 руб; B: 30 минут / 100 руб; C: 25 минут / 200 руб
    return [
        candidate("A", drive=16, walk=4, parking="300"),
        candidate("B", drive=24, walk=6, parking="100"),
        candidate("C", drive=19, walk=6, parking="200"),
    ]

# проверяем, что в режиме "быстрее" парковки сортируются по общему времени пути
def test_pr35_expected_order_on_seed(seed: list[ParkingCandidate]) -> None:
    assert ids(rank_faster(seed)) == ["A", "C", "B"]

# проверяем, что в режиме "дешевле" парковки сортируются от самой дешёвой к самой дорогой
def test_pr36_expected_order_on_seed(seed: list[ParkingCandidate]) -> None:
    assert ids(rank_cheaper(seed)) == ["B", "C", "A"]

# проверяем, что при одинаковом времени пути более дешевая парковка будет первой
def test_pr35_equal_time_cheaper_first() -> None:
    more_expensive = candidate("A", drive=15, walk=5, parking="300")
    cheaper = candidate("B", drive=12, walk=8, parking="100")
    assert ids(rank_faster([more_expensive, cheaper])) == ["B", "A"]

# проверяем, что при одинаковой полной стоимости первой будет парковка с меньшим временем пути
def test_pr36_equal_full_price_faster_first() -> None:
    slow = candidate("A", drive=30, walk=5, parking="80", road="20")
    fast = candidate("B", drive=10, walk=5, parking="60", road="40")
    assert ids(rank_cheaper([slow, fast])) == ["B", "A"]

# проверяем, что при сортировке учитывается не только цена парковки, но и расходы на дорогу
def test_pr36_road_cost_is_included_not_just_parking() -> None:
    # бесплатная стоянка не обязательно дешевле полной поездки
    free_parking = candidate("A", drive=15, walk=2, parking="0", road="80")
    paid_parking = candidate("B", drive=20, walk=3, parking="40", road="10")
    assert ids(rank_cheaper([free_parking, paid_parking])) == ["B", "A"]

# проверяем, что режим "дешевле" правильно использует стоимость, рассчитанную нашим калькулятором тарифов
def test_pr36_free_hours_from_existing_tariff_calculator() -> None:
    free_hours = calculate_parking_cost(
        parking_id=2,
        arrival_time=datetime(2026, 10, 16, 20, 0),
        departure_time=datetime(2026, 10, 16, 22, 0),
        vehicle_type="car",
        tariffs=build_demo_tariffs(),
    )
    assert free_hours == Decimal("0.00")
    free = candidate("A", drive=20, walk=5, parking=str(free_hours), road="0")
    paid = candidate("B", drive=10, walk=5, parking="100", road="0")
    assert ids(rank_cheaper([paid, free])) == ["A", "B"]

# проверяем, что неизвестные расходы на дорогу не считаются нулевыми,
# а парковка с неизвестной полной стоимостью ставится в конец списка
def test_unknown_price_is_not_assumed_free() -> None:
    unknown_road_cost = candidate("A", drive=10, walk=5, parking="0", road=None)
    known = candidate("B", drive=20, walk=5, parking="50", road="0")
    assert unknown_road_cost.total_cost_rub is None
    assert ids(rank_cheaper([unknown_road_cost, known])) == ["B", "A"]

# проверяем, что парковка с неизвестным временем пути оказывается в конце списка в режиме "быстрее"
def test_missing_route_goes_last_for_faster() -> None:
    missing = candidate("A", drive=None, walk=2, parking="0")
    valid = candidate("B", drive=10, walk=5, parking="20")
    assert missing.total_time is None
    assert ids(rank_faster([missing, valid])) == ["B", "A"]

# проверяем, что парковка без свободных мест исключается, даже если она быстрее остальных
def test_only_confirmed_unavailability_excluded(seed: list[ParkingCandidate]) -> None:
    unavailable = candidate("X", drive=1, walk=1, parking="0", available=False)
    # seed не имеет данных о занятости: эти варианты не исключаем.
    assert ids(rank_faster([unavailable, *seed])) == ["A", "C", "B"]

# проверяем, что парковки за пределами заданного радиуса исключаются из результатов сортировки
def test_filter_radius(seed: list[ParkingCandidate]) -> None:
    far = candidate("X", drive=1, walk=1, parking="0", lat=55.85, lon=37.75)
    assert ids(rank_faster([far, *seed], destination=LatLon(55.75, 37.62), radius_m=500)) == ["A", "C", "B"]

# проверяем, что оба режима возвращают пустой список, если подходящих парковок нет
def test_empty_input() -> None:
    assert rank_faster([]) == []
    assert rank_cheaper([]) == []

# проверяем, что программа выдаёт ошибку при неправильном режиме или если указан радиус без координат цели
# type: #ignore[arg-type] нужен, чтобы проверка типов не ругалась на этот аргумент
def test_invalid_mode_and_incomplete_radius(seed: list[ParkingCandidate]) -> None:
    with pytest.raises(ValueError, match="режим"):
        rank_candidates(seed, "random")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="вместе"):
        rank_faster(seed, radius_m=500)

# проверяем, что программа не принимает отрицательную стоимость парковки
def test_negative_cost_rejected() -> None:
    with pytest.raises(ValueError, match="неотрицательным"):
        candidate("A", drive=5, walk=2, parking="-10")

# проверяем, что при одинаковой стоимости и времени парковки сортируются по идентификатору
def test_deterministic_tie_by_id() -> None:
    a = candidate("A", drive=5, walk=5, parking="100")
    b = candidate("B", drive=5, walk=5, parking="100")
    assert ids(rank_faster([b, a])) == ["A", "B"]
    assert ids(rank_cheaper([b, a])) == ["A", "B"]


def test_pareto_front() -> None:
    # Создаём четыре парковки с разным временем и стоимостью
    a = candidate("A", drive=8, walk=2, parking="300")
    b = candidate("B", drive=10, walk=5, parking="200")
    c = candidate("C", drive=15, walk=5, parking="100")
    d = candidate("D", drive=20, walk=5, parking="250")

    # Проверяем, что алгоритм исключает заведомо худшую парковку D
    result = find_pareto_front([a, b, c, d])

    assert ids(result) == ["A", "B", "C"]


def test_rank_with_preferences() -> None:
    # Создаём три парковки с разными временем и стоимостью
    a = candidate("A", drive=8, walk=2, parking="300")
    b = candidate("B", drive=18, walk=2, parking="100")
    c = candidate("C", drive=12, walk=3, parking="180")

    items = [a, b, c]

    # Проверяем выбор при разных положениях ползунка
    assert ids(rank_with_preferences(items, 25))[0] == "B"
    assert ids(rank_with_preferences(items, 50))[0] == "C"
    assert ids(rank_with_preferences(items, 75))[0] == "A"


def test_rank_with_preferences_extremes() -> None:
    # Создаём две парковки: быструю дорогую и медленную дешёвую
    a = candidate("A", drive=8, walk=2, parking="300")
    b = candidate("B", drive=18, walk=2, parking="100")

    # При положении 0 выбираем самую дешёвую
    assert ids(rank_with_preferences([a, b], 0)) == ["B", "A"]

    # При положении 100 выбираем самую быструю
    assert ids(rank_with_preferences([a, b], 100)) == ["A", "B"]


def test_pareto_matches_oracle() -> None:
    a = candidate("A", drive=8, walk=2, parking="300")
    b = candidate("B", drive=10, walk=5, parking="200")
    c = candidate("C", drive=15, walk=5, parking="100")
    d = candidate("D", drive=20, walk=5, parking="250")

    items = [d, b, a, c]

    expected = pareto_oracle(items)
    actual = find_pareto_front(items)

    assert ids(actual) == ids(expected)

#Проверка оракула с заранее известным результатом
def test_pareto_oracle_known_result() -> None:
    a = candidate("A", drive=8, walk=2, parking="100")
    b = candidate("B", drive=10, walk=5, parking="200")
    c = candidate("C", drive=15, walk=5, parking="50")

    result = pareto_oracle([a, b, c])

    assert ids(result) == ["A", "C"]

#стахостическое тестирование
def test_pareto_random_against_oracle() -> None:
    rng = random.Random(42)

    for case_number in range(500):
        items = []

        # Генерируем случайное количество парковок
        for i in range(rng.randint(0, 30)):
            items.append(
                candidate(
                    str(i),
                    drive=rng.choice([None, rng.randint(1, 40)]),
                    walk=rng.choice([None, rng.randint(1, 20)]),
                    parking=rng.choice([None, str(rng.randint(0, 500))]),
                    available=rng.choice([True, False, None]),
                )
            )

        # Результат нашего быстрого алгоритма
        actual = ids(find_pareto_front(items))

        # Результат тестового оракула
        expected = ids(pareto_oracle(items))

        # Проверяем совпадение
        assert actual == expected, (
            f"Несовпадение в наборе №{case_number}"
        )


def test_pareto_performance() -> None:
    for size in [100, 500, 1000]:
        # Создаём парковки для сравнения
        items = [
            candidate(
                str(i),
                drive=i + 1,
                walk=1,
                parking=str(size - i),
            )
            for i in range(size)
        ]

        # Измеряем время быстрого алгоритма
        start = perf_counter()
        fast_result = find_pareto_front(items)
        fast_time = perf_counter() - start

        # Измеряем время полного перебора
        start = perf_counter()
        oracle_result = pareto_oracle(items)
        oracle_time = perf_counter() - start

        # Убеждаемся, что ответы совпадают
        assert ids(fast_result) == ids(oracle_result)

        print(f"\nКоличество парковок: {size}")
        print(f"Быстрый алгоритм: {fast_time:.6f} сек.")
        print(f"Оракул: {oracle_time:.6f} сек.")


def test_pareto_random_performance() -> None:
    rng = random.Random(42)

    for size in [100, 1000, 100_000]:
        items = [
            candidate(
                str(i),
                drive=rng.randint(1, 60),
                walk=rng.randint(1, 20),
                parking=str(rng.randint(0, 1000)),
                available=True,
            )
            for i in range(size)
        ]

        fast_times = []
        oracle_times = []

        for _ in range(5):
            # Измеряем быстрый алгоритм
            start = perf_counter()
            fast_result = find_pareto_front(items)
            fast_times.append(perf_counter() - start)

            # Измеряем оракул
            start = perf_counter()
            oracle_result = pareto_oracle(items)
            oracle_times.append(perf_counter() - start)

        # Проверяем совпадение результатов
        assert ids(fast_result) == ids(oracle_result)

        # Вычисляем медианное время
        fast_median = median(fast_times)
        oracle_median = median(oracle_times)

        print(f"\nКоличество парковок: {size}")
        print(f"Быстрый алгоритм: {fast_median:.6f} сек.")
        print(f"Оракул: {oracle_median:.6f} сек.")
        print(f"Ускорение: {oracle_median / fast_median:.2f} раза")

@pytest.mark.parametrize("preference", [-1, 101])
def test_rank_with_preferences_invalid_value(
    preference: int,
) -> None:
    a = candidate("A", drive=8, walk=2, parking="300")

    with pytest.raises(ValueError):
        rank_with_preferences([a], preference)

def test_pareto_equal_candidates() -> None:
    a = candidate("A", drive=8, walk=2, parking="100")
    b = candidate("B", drive=5, walk=5, parking="100")
    c = candidate("C", drive=10, walk=5, parking="200")

    items = [c, b, a]

    assert ids(find_pareto_front(items)) == ["A", "B"]
    assert ids(pareto_oracle(items)) == ["A", "B"]
