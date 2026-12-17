"""Пространственная индексация дорожных сегментов через R-tree.

Индекс используется только для поиска кандидатов. Точное расстояние до сегмента
вычисляется по его реальной геометрии в :class:`GraphResolver`.
"""

from collections.abc import Sequence
from threading import Lock
from typing import Protocol

import rtree.index

from parkly.routing.types import LatLon

from .geo import meters_per_degree_lon
from .geometry import GeometryStore

_METERS_PER_DEGREE_LAT = 111_320.0


class SpatialIndex(Protocol):
    """Интерфейс пространственного индекса сегментов.

    Индекс возвращает только кандидатов. Точное расстояние до реальной
    геометрии вычисляет резолвер.
    """

    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]:
        """Возвращает сегменты в радиусе от точки.

        Args:
            point: Центр поиска.
            radius_m: Радиус в метрах.

        Returns:
            Индексы сегментов-кандидатов.
        """
        ...

    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]:
        """Возвращает сегменты, пересекающие bbox.

        Args:
            min_lat: Минимальная широта.
            min_lon: Минимальная долгота.
            max_lat: Максимальная широта.
            max_lon: Максимальная долгота.

        Returns:
            Индексы сегментов.
        """
        ...


class RTreeSpatialIndex:
    """R-tree индекс сегментов через библиотеку `rtree`.

    Индекс строится один раз при инициализации движка. Чтение защищено
    блокировкой, потому что запросы могут выполняться из разных потоков.

    Args:
        geometry: Хранилище геометрии сегментов.

    Examples:
        >>> index = RTreeSpatialIndex(graph.geometry)
        >>> 0 in index.candidates(LatLon(55.0, 37.0), radius_m=100.0)
        True
    """

    def __init__(self, geometry: GeometryStore) -> None:
        """Индексирует ограничивающие прямоугольники сегментов.

        Args:
            geometry: Хранилище геометрии.
        """
        self._index = rtree.index.Index()
        self._lock = Lock()
        for segment_index in range(geometry.segment_count):
            self._insert(geometry, segment_index)

    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]:
        """Ищет сегменты в радиусе от точки.

        Args:
            point: Центр поиска.
            radius_m: Радиус в метрах.

        Returns:
            Кортеж индексов сегментов-кандидатов.
        """
        lat_delta = radius_m / _METERS_PER_DEGREE_LAT
        lon_delta = radius_m / meters_per_degree_lon(point.lat)
        return self.search_bounds(
            point.lat - lat_delta,
            point.lon - lon_delta,
            point.lat + lat_delta,
            point.lon + lon_delta,
        )

    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]:
        """Ищет сегменты в прямоугольной области.

        Args:
            min_lat: Минимальная широта.
            min_lon: Минимальная долгота.
            max_lat: Максимальная широта.
            max_lon: Максимальная долгота.

        Returns:
            Кортеж индексов сегментов.
        """
        with self._lock:
            return tuple(self._index.intersection((min_lon, min_lat, max_lon, max_lat)))

    def _insert(self, geometry: GeometryStore, segment_index: int) -> None:
        """Добавляет сегмент в R-tree.

        Args:
            geometry: Хранилище геометрии.
            segment_index: Индекс сегмента.
        """
        min_lat, min_lon, max_lat, max_lon = geometry.bounds(segment_index)
        self._index.insert(segment_index, (min_lon, min_lat, max_lon, max_lat))
