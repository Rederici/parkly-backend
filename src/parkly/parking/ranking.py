"""Модуль для сортировки парковок по времени и стоимости
Сам не ищет парковки и не рассчитывает маршруты или цены
Для сравнения использует данные из других частей Parkly
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from math import asin, cos, isfinite, radians, sin, sqrt
from typing import Literal

from parkly.parking.schemas import Parking  # модель парковки
from parkly.routing.types import LatLon, TravelCost  # координаты точки, данные о маршруте

RankingMode = Literal["faster", "cheaper"]  # режимы сортировки парковок


# создаем класс для хранения данных о парковке
# frozen=True запрещает изменять поля после создания объекта
# slots=True ограничивает набор атрибутов
@dataclass(frozen=True, slots=True)
class ParkingCandidate:
    """Хранит данные о парковке, времени пути и стоимости
    None означает, что информация неизвестна, а не равна нулю
    has_available_spaces=False означает, что свободных мест точно нет
    """

    parking: Parking  # модель парковки
    driving: TravelCost | None  # время и расстояние автомобильного маршрута, если маршрут не рассчитан, может быть None
    walking: TravelCost | None  # для пешего маршрута
    parking_cost_rub: Decimal | None  # стоимость стоянки на парковке
    road_cost_rub: Decimal | None  # расходы на дорогу
    has_available_spaces: bool | None = None  # есть ли свободные места

    def __post_init__(self) -> None:  # проврека правильности данных
        for name in ("parking_cost_rub", "road_cost_rub"):  # проверка стоимости
            value = getattr(self, name)
            # если стоимость указана, проверяем, что это конечное число не меньше нуля
            if value is not None and (not value.is_finite() or value < 0):
                raise ValueError(f"{name} должно быть неотрицательным конечным числом")
        for name in ("driving", "walking"):  # проверка маршрута
            route = getattr(self, name)
            # проверяем, что у маршрутов нет отрицательного времени, отрицательного или бесконечного расстояния
            if route is not None and (
                    route.duration < timedelta(0)
                    or not isfinite(route.distance_m)
                    or route.distance_m < 0
            ):
                raise ValueError(f"{name} содержит некорректное время или расстояние")

    @property
    # вычисляет общее время пути до цели, складывая время на машине и пешком
    # возвращает timedelta с общим временем, если хотя бы один маршрут неизвестен None
    def total_time(self) -> timedelta | None:
        """На автомобиле + пешком, отсутствующий участок не принимается за ноль"""
        if self.driving is None or self.walking is None:
            return None
        return self.driving.duration + self.walking.duration

    @property
    # считает полную стоимость: парковка + дорога
    # возвращает Decimal с суммой или None, если одна из стоимостей неизвестна
    def total_cost_rub(self) -> Decimal | None:
        """Парковка за весь интервал + расходы на дорогу, когда известны оба"""
        if self.parking_cost_rub is None or self.road_cost_rub is None:
            return None
        return self.parking_cost_rub + self.road_cost_rub


# рассчитываем примерное расстояние между парковкой и целью по координатам
# используем формулу гаверсинусов, результат в метрах
def _air_distance_m(point: LatLon, destination: LatLon) -> float:
    """Считает расстояние между двумя точками по прямой в метрах."""
    lat1, lat2 = radians(point.lat), radians(destination.lat)
    dlat = lat2 - lat1  # разница по широте
    dlon = radians(destination.lon - point.lon)  # разница по долготе
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * 6_371_000 * asin(min(1.0, sqrt(h)))


def rank_candidates(
        candidates: Iterable[ParkingCandidate],  # набор парковок для сортировок
        mode: RankingMode,  # критерий сортировки, по времени или по стоимости
        *,  # следующие параметры передаем по имени
        destination: LatLon | None = None,  # координаты места назначения
        radius_m: float | None = None,  # максимальное расстояние от парковки до места
) -> list[ParkingCandidate]:  # возвращаем отсортированный список
    """Сортирует парковки по времени или стоимости.
    В режиме faster сначала сравнивает время, затем цену;
    В режиме cheaper сначала сравнивает цену, затем время;
    Парковки с неизвестными значениями ставит в конец.
    Исключает парковки, если точно известно, что свободных мест нет.
    """
    if mode not in ("faster", "cheaper"):  # проверка корректности режима
        raise ValueError(f"Неизвестный режим ранжирования: {mode}")
    if (destination is None) != (radius_m is None):  # проверка: координаты цели и радиус указаны вместе, иначе ошибка
        raise ValueError("Для отбора по радиусу нужны destination и radius_m вместе")
    if radius_m is not None and (not isfinite(
            radius_m) or radius_m <= 0):  # если радиус указан, проверяем что он больше нуля, и явл. конечным числом
        raise ValueError("radius_m должен быть положительным конечным числом")

    # отбираем парковки, для которых нет подтверждения, что все места заняты
    available = (candidate for candidate in candidates if candidate.has_available_spaces is not False)
    # если указаны координаты цели и радиус, оставляем только парковки,
    # которые находятся в пределах этого радиуса по прямой
    if destination is not None and radius_m is not None:
        available = (
            candidate
            for candidate in available
            if _air_distance_m(
            LatLon(lat=candidate.parking.point.lat, lon=candidate.parking.point.lon), destination
        ) <= radius_m
        )

    # подготавливаем время парковки для сортировки, если время неизвестно, парковка должна оказаться в конце списка
    def time_key(candidate: ParkingCandidate) -> tuple[bool, timedelta]:
        duration = candidate.total_time
        return duration is None, duration if duration is not None else timedelta.max

    # подготавливаем стоимость парковки для сортировки, если стоимость неизвестна, парковка будет в конце списка
    def price_key(candidate: ParkingCandidate) -> tuple[bool, Decimal]:
        price = candidate.total_cost_rub
        return price is None, price if price is not None else Decimal("Infinity")

    if mode == "faster":
        # в режиме "faster" сортируем парковки сначала по времени, при одинаковом времени по цене, а затем по ID
        return sorted(available, key=lambda c: (time_key(c), price_key(c), c.parking.id))
    # в режиме "дешевле" сначала сортируем по стоимости, если цены одинаковые по времени, затем по ID
    return sorted(available, key=lambda c: (price_key(c), time_key(c), c.parking.id))


# функция для режима "faster", вызывает общую функцию сортировки, передавая ей режим "faster"
def rank_faster(
        candidates: Iterable[ParkingCandidate],
        *,
        destination: LatLon | None = None,
        radius_m: float | None = None,
) -> list[ParkingCandidate]:
    """PR-35: самое быстрое общее время (вождение + пешком) сначала."""
    return rank_candidates(candidates, "faster", destination=destination, radius_m=radius_m)


# функция для режима "cheaper", вызывает общую функцию сортировки, передавая ей режим "cheaper"
def rank_cheaper(
        candidates: Iterable[ParkingCandidate],
        *,
        destination: LatLon | None = None,
        radius_m: float | None = None,
) -> list[ParkingCandidate]:
    """PR-36: самая низкая полная стоимость сначала."""
    return rank_candidates(candidates, "cheaper", destination=destination, radius_m=radius_m)


def find_pareto_front(
        candidates: list[ParkingCandidate],
) -> list[ParkingCandidate]:
    """Находит парковки, которые не хуже остальных одновременно по времени и цене."""

    rows = []

    for candidate in candidates:
        if candidate.has_available_spaces is False:
            continue

        time = candidate.total_time
        cost = candidate.total_cost_rub

        if time is None or cost is None:
            continue

        rows.append((time, cost, candidate.parking.id, candidate))

    # Сначала сортируем по времени, затем по стоимости и ID
    rows.sort(key=lambda row: (row[0], row[1], row[2]))

    result = []
    best_cost = None
    best_time = None

    for time, cost, _id, candidate in rows:

        if best_cost is None or cost < best_cost:
            result.append(candidate)
            best_cost = cost
            best_time = time

        elif cost == best_cost and time == best_time:
            result.append(candidate)

    return result


def rank_with_preferences(
    candidates: list[ParkingCandidate],
    preference: int,
) -> list[ParkingCandidate]:
    """Сортирует Парето-оптимальные парковки с учётом положения ползунка."""

    if not 0 <= preference <= 100:
        raise ValueError("Положение ползунка должно быть от 0 до 100")

    # Сначала получаем множество Парето
    front = find_pareto_front(candidates)

    # Крайнее положение: учитываем только время
    if preference == 100:
        return sorted(
            front,
            key=lambda c: (c.total_time, c.total_cost_rub, c.parking.id),
        )

    # Рассчитываем коэффициент времени
    k = Decimal("0.4") * Decimal(preference)

    # Расчет оценки
    def score_key(candidate: ParkingCandidate) -> tuple[Decimal, timedelta, str]:
        time = candidate.total_time
        cost = candidate.total_cost_rub

        # В множестве Парето мы оставили только полные данные
        assert time is not None and cost is not None

        minutes = Decimal(str(time.total_seconds())) / Decimal("60")

        # Итоговая оценка парковки
        score = cost + k * minutes

        return score, time, candidate.parking.id

    return sorted(front, key=score_key)

