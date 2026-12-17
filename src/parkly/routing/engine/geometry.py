"""Хранение и обработка геометрии дорожных сегментов.

Геометрия хранится отдельно от CSR в плоских массивах и используется
для проекции координат, нарезки частичных рёбер и восстановления маршрута.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from parkly.routing.types import LatLon, Polyline

from .geo import haversine_m, project_coordinates

type FloatArray = NDArray[np.float64]
type IntArray = NDArray[np.int32]


@dataclass(frozen=True, slots=True)
class Projection:
    """Результат проекции точки на геометрию сегмента.

    Attributes:
        segment_index: Индекс сегмента.
        distance_m: Расстояние от исходной точки до проекции.
        position_m: Позиция проекции вдоль геометрии от её начала.
        fraction: Позиция в долях длины сегмента.
        location: Координаты проекции.
    """

    segment_index: int
    distance_m: float
    position_m: float
    fraction: float
    location: LatLon


class GeometryStore:
    """Хранилище геометрии дорожных сегментов.

    Геометрия хранится в плоских numpy-массивах: координаты всех сегментов
    идут подряд, а `offsets` задаёт границы каждого сегмента. Это отделяет
    геометрию от CSR и позволяет восстанавливать маршрут без копирования
    координат в объекты на этапе поиска.

    Args:
        geometries: Последовательность ломаных, по одной на сегмент.

    Raises:
        ValueError: Если какая-то ломаная содержит меньше двух точек.

    Examples:
        >>> store = GeometryStore([(LatLon(55.0, 37.0), LatLon(55.0, 37.001))])
        >>> store.length_m(0) > 0
        True
    """

    def __init__(self, geometries: Sequence[Polyline]) -> None:
        """Строит плоские массивы геометрии и кумулятивных длин.

        Args:
            geometries: Ломаные сегментов.

        Raises:
            ValueError: Если ломаная содержит меньше двух точек.
        """
        lat: list[float] = []
        lon: list[float] = []
        cumulative: list[float] = []
        offsets: list[int] = [0]
        lengths: list[float] = []
        min_lat: list[float] = []
        min_lon: list[float] = []
        max_lat: list[float] = []
        max_lon: list[float] = []

        for polyline in geometries:
            if len(polyline) < 2:
                raise ValueError("Геометрия сегмента требует минимум 2 точки")
            running = 0.0
            for index, point in enumerate(polyline):
                if index > 0:
                    running += haversine_m(polyline[index - 1], point)
                lat.append(point.lat)
                lon.append(point.lon)
                cumulative.append(running)
            offsets.append(len(lat))
            lengths.append(running)
            min_lat.append(min(point.lat for point in polyline))
            min_lon.append(min(point.lon for point in polyline))
            max_lat.append(max(point.lat for point in polyline))
            max_lon.append(max(point.lon for point in polyline))

        self._lat = _readonly(np.asarray(lat, dtype=np.float64))
        self._lon = _readonly(np.asarray(lon, dtype=np.float64))
        self._cumulative = _readonly(np.asarray(cumulative, dtype=np.float64))
        self._offsets = _readonly(np.asarray(offsets, dtype=np.int32))
        self._lengths = _readonly(np.asarray(lengths, dtype=np.float64))
        self._min_lat = _readonly(np.asarray(min_lat, dtype=np.float64))
        self._min_lon = _readonly(np.asarray(min_lon, dtype=np.float64))
        self._max_lat = _readonly(np.asarray(max_lat, dtype=np.float64))
        self._max_lon = _readonly(np.asarray(max_lon, dtype=np.float64))

    @property
    def segment_count(self) -> int:
        """Возвращает количество сегментов.

        Returns:
            Число хранимых геометрий.
        """
        return len(self._lengths)

    def length_m(self, segment_index: int) -> float:
        """Возвращает длину сегмента.

        Args:
            segment_index: Индекс сегмента.

        Returns:
            Длина в метрах.
        """
        return float(self._lengths[segment_index])

    def bounds(self, segment_index: int) -> tuple[float, float, float, float]:
        """Возвращает ограничивающий прямоугольник сегмента.

        Args:
            segment_index: Индекс сегмента.

        Returns:
            Кортеж `(min_lat, min_lon, max_lat, max_lon)` в градусах.
        """
        return (
            float(self._min_lat[segment_index]),
            float(self._min_lon[segment_index]),
            float(self._max_lat[segment_index]),
            float(self._max_lon[segment_index]),
        )

    def polyline(self, segment_index: int) -> Polyline:
        """Возвращает ломаную сегмента как кортеж точек.

        Args:
            segment_index: Индекс сегмента.

        Returns:
            Последовательность :class:`LatLon`.
        """
        start = self._offsets[segment_index]
        end = self._offsets[segment_index + 1]
        return tuple(LatLon(float(self._lat[index]), float(self._lon[index])) for index in range(start, end))

    def point_at(self, segment_index: int, distance_m: float) -> LatLon:
        """Возвращает точку на заданном расстоянии вдоль сегмента.

        Args:
            segment_index: Индекс сегмента.
            distance_m: Расстояние от начала геометрии.

        Returns:
            Интерполированная точка; расстояние ограничивается длиной сегмента.
        """
        start = int(self._offsets[segment_index])
        end = int(self._offsets[segment_index + 1])
        length = self.length_m(segment_index)
        position = max(0.0, min(length, distance_m))
        cumulative = self._cumulative[start:end]
        index = int(np.searchsorted(cumulative, position, side="right")) - 1
        index = max(0, min(index, end - start - 2))
        segment_start = float(cumulative[index])
        segment_end = float(cumulative[index + 1])
        fraction = 0.0 if segment_end == segment_start else (position - segment_start) / (segment_end - segment_start)
        lat = self._lerp(self._lat[start + index], self._lat[start + index + 1], fraction)
        lon = self._lerp(self._lon[start + index], self._lon[start + index + 1], fraction)
        return LatLon(lat, lon)

    def slice(self, segment_index: int, start_m: float, end_m: float) -> Polyline:
        """Вырезает часть геометрии между двумя позициями.

        Если `start_m > end_m`, результат возвращается в обратном направлении.

        Args:
            segment_index: Индекс сегмента.
            start_m: Начальная позиция вдоль геометрии.
            end_m: Конечная позиция вдоль геометрии.

        Returns:
            Ломаную с конечными точками на заданных позициях.

        Examples:
            >>> part = store.slice(0, 10.0, 50.0)
            >>> len(part) >= 2
            True
        """
        length = self.length_m(segment_index)
        start = max(0.0, min(length, start_m))
        end = max(0.0, min(length, end_m))
        if start == end:
            return (self.point_at(segment_index, start),)
        reverse = start > end
        lower, upper = (end, start) if reverse else (start, end)

        points: list[LatLon] = [self.point_at(segment_index, lower)]
        offset = int(self._offsets[segment_index])
        count = int(self._offsets[segment_index + 1]) - offset
        cumulative = self._cumulative[offset : offset + count]
        for index in range(1, count - 1):
            position = float(cumulative[index])
            if lower < position < upper:
                points.append(LatLon(float(self._lat[offset + index]), float(self._lon[offset + index])))
        points.append(self.point_at(segment_index, upper))

        if reverse:
            points.reverse()
        return _dedupe(points)

    def project(self, segment_index: int, point: LatLon) -> Projection:
        """Проецирует точку на реальную геометрию сегмента.

        Перебирает все участки ломаной и выбирает ближайшую проекцию,
        а не только ближайшую вершину или ограничивающий прямоугольник.

        Args:
            segment_index: Индекс сегмента.
            point: Исходная точка.

        Returns:
            :class:`Projection` с расстоянием, позицией и координатами проекции.

        Examples:
            >>> projection = store.project(0, LatLon(55.000, 37.0005))
            >>> 0.0 <= projection.fraction <= 1.0
            True
        """
        offset = int(self._offsets[segment_index])
        count = int(self._offsets[segment_index + 1]) - offset
        best_distance = float("inf")
        best_position = 0.0
        best_location = LatLon(float(self._lat[offset]), float(self._lon[offset]))

        for index in range(count - 1):
            first = offset + index
            second = first + 1
            cumulative_start = float(self._cumulative[first])
            cumulative_end = float(self._cumulative[second])
            if cumulative_end <= cumulative_start:
                continue
            fraction, distance = project_coordinates(
                point,
                float(self._lat[first]),
                float(self._lon[first]),
                float(self._lat[second]),
                float(self._lon[second]),
            )
            if distance >= best_distance:
                continue
            best_distance = distance
            best_position = cumulative_start + fraction * (cumulative_end - cumulative_start)
            best_location = LatLon(
                self._lerp(self._lat[first], self._lat[second], fraction),
                self._lerp(self._lon[first], self._lon[second], fraction),
            )

        length = self.length_m(segment_index)
        fraction = 0.0 if length == 0.0 else best_position / length
        return Projection(
            segment_index=segment_index,
            distance_m=best_distance,
            position_m=best_position,
            fraction=fraction,
            location=best_location,
        )

    @staticmethod
    def _lerp(first: float, second: float, fraction: float) -> float:
        """Линейно интерполирует два числа.

        Args:
            first: Первое значение.
            second: Второе значение.
            fraction: Доля от 0 до 1.

        Returns:
            Интерполированное значение.
        """
        return float(first) + (float(second) - float(first)) * fraction


def _dedupe(points: Sequence[LatLon]) -> Polyline:
    """Удаляет подряд идущие одинаковые точки.

    Args:
        points: Исходная последовательность точек.

    Returns:
        Кортеж без соседних дубликатов.
    """
    result: list[LatLon] = []
    for point in points:
        if not result or result[-1] != point:
            result.append(point)
    return tuple(result)


def _readonly[T: np.generic](array: NDArray[T]) -> NDArray[T]:
    """Помечает numpy-массив как доступный только для чтения.

    Args:
        array: Исходный массив.

    Returns:
        Тот же массив с `writeable=False`.
    """
    array.flags.writeable = False
    return array
