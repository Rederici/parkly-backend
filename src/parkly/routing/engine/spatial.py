import math
from collections.abc import Iterable, Sequence
from threading import RLock
from typing import Protocol

import rtree.index

from parkly.routing.types import LatLon

from .geo import EARTH_RADIUS_M, project_coordinates
from .geometry import GeometryStore

# границы прямоугольника: min_lat, min_lon, max_lat, max_lon
type Bounds = tuple[float, float, float, float]
# количество метров в одном градусе широты
_METERS_PER_DEGREE_LAT = math.pi * EARTH_RADIUS_M / 180.0


# интерфейс для работы с пространственным индексом
# независимо от его внутренней реализации
class SpatialIndex(Protocol):
    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]: ...

    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]: ...


# расширенный интерфейс для изменения индекса и поиска ближайших объектов
class MutableSpatialIndex(SpatialIndex, Protocol):
    def insert_point(self, object_id: int, point: LatLon) -> None: ...

    def insert_bounds(self, object_id: int, min_lat: float, min_lon: float, max_lat: float, max_lon: float) -> None: ...

    def nearest(self, point: LatLon, *, k: int = 1, radius_m: float | None = None) -> Sequence[int]: ...

    def clear(self) -> None: ...

    def rebuild(self, geometry: GeometryStore | None = None, *, entries: Iterable[tuple[int, Bounds]] = ()) -> None: ...


# реализация пространственного индекса на основе R-Tree
class RTreeSpatialIndex:
    def __init__(self, geometry: GeometryStore | None = None) -> None:
        # блокировка для безопасной работы с индексом
        self._lock = RLock()
        # создаём пустое R-дерево
        self._index = rtree.index.Index()
        # храним границы объектов для расчёта расстояний и проверки ID
        self._bounds: dict[int, Bounds] = {}
        # сохраняем исходную геометрию дорожных сегментов
        self._geometry = geometry
        # заполняем индекс, если передана геометрия дорог
        if geometry is not None:
            self.rebuild(geometry)

    # добавляем точку как прямоугольник с совпадающими границами
    def insert_point(self, object_id: int, point: LatLon) -> None:
        self.insert_bounds(object_id, point.lat, point.lon, point.lat, point.lon)

    # добавляем объект в индекс по границам его прямоугольника
    def insert_bounds(self, object_id: int, min_lat: float, min_lon: float, max_lat: float, max_lon: float) -> None:
        with self._lock:
            self._insert(self._index, self._bounds, object_id, (min_lat, min_lon, max_lat, max_lon))

    # поиск кандидатов в прямоугольной области вокруг заданной точки
    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]:
        if not math.isfinite(radius_m) or radius_m < 0:
            raise ValueError("Радиус должен быть конечным и неотрицательным")
        # переводим радиус поиска из метров в градусы широты
        lat_delta = radius_m / _METERS_PER_DEGREE_LAT
        # учитываем зависимость длины градуса долготы от широты
        lon_scale = _METERS_PER_DEGREE_LAT * math.cos(math.radians(point.lat))
        lon_delta = radius_m / lon_scale if lon_scale > 1e-12 else 360.0
        # немного расширяем границы для учёта погрешности округления
        return self.search_bounds(
            math.nextafter(point.lat - lat_delta, -math.inf),
            math.nextafter(point.lon - min(lon_delta, 360.0), -math.inf),
            math.nextafter(point.lat + lat_delta, math.inf),
            math.nextafter(point.lon + min(lon_delta, 360.0), math.inf),
        )

    # поиск объектов, прямоугольники которых пересекаются с заданной областью
    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]:
        with self._lock:
            return tuple(self._index.intersection((min_lon, min_lat, max_lon, max_lat)))

    # поиск k ближайших объектов с учётом расстояния в метрах
    def nearest(self, point: LatLon, *, k: int = 1, radius_m: float | None = None) -> Sequence[int]:
        if k < 1:
            raise ValueError("k должно быть положительным")
        if radius_m is not None and (not math.isfinite(radius_m) or radius_m < 0):
            raise ValueError("Радиус должен быть конечным и неотрицательным")
        with self._lock:
            if not self._bounds:
                return ()
            if radius_m is None:
                # получаем предварительных кандидатов для определения радиуса поиска
                seed = tuple(self._index.nearest((point.lon, point.lat, point.lon, point.lat), k))
                radius = max(self._distance_m(object_id, point) for object_id in seed)
                # ищем всех кандидатов в рассчитанном радиусе
                candidate_ids = self.candidates(point, radius_m=radius) if math.isfinite(radius) else self._bounds
            else:
                candidate_ids = self.candidates(point, radius_m=radius_m)
            # рассчитываем расстояния до кандидатов и сортируем их
            ranked = sorted((self._distance_m(object_id, point), object_id) for object_id in candidate_ids)
            # исключаем неподходящие объекты и возвращаем до k ближайших
            return tuple(
                object_id
                for distance, object_id in ranked
                if math.isfinite(distance) and (radius_m is None or distance <= radius_m)
            )[:k]

    # полностью очищаем пространственный индекс
    def clear(self) -> None:
        self.rebuild()

    # перестраиваем пространственный индекс на основе новых данных
    def rebuild(self, geometry: GeometryStore | None = None, *, entries: Iterable[tuple[int, Bounds]] = ()) -> None:
        new_index = rtree.index.Index()
        new_bounds: dict[int, Bounds] = {}
        # добавляем в новое дерево все дорожные сегменты
        if geometry is not None:
            for segment_index in range(geometry.segment_count):
                self._insert(new_index, new_bounds, segment_index, geometry.bounds(segment_index))
        # добавляем дополнительные объекты
        for object_id, bounds in entries:
            self._insert(new_index, new_bounds, object_id, bounds)
        # заменяем старый индекс только после построения нового
        with self._lock:
            self._index = new_index
            self._bounds = new_bounds
            self._geometry = geometry

    @staticmethod
    def _insert(tree: rtree.index.Index, stored_bounds: dict[int, Bounds], object_id: int, bounds: Bounds) -> None:
        # проверяем, не был ли объект уже добавлен
        if object_id in stored_bounds:
            raise ValueError(f"Объект {object_id} уже существует в индексе")
        min_lat, min_lon, max_lat, max_lon = bounds
        # проверяем корректность границ объекта
        if not (-90 <= min_lat <= max_lat <= 90 and -180 <= min_lon <= max_lon <= 180):
            raise ValueError("Некорректные границы объекта")
        # передаём координаты в порядке X, Y (долгота, широта)
        tree.insert(object_id, (min_lon, min_lat, max_lon, max_lat))
        stored_bounds[object_id] = bounds

    # расчёт расстояния от заданной точки до объекта в метрах
    def _distance_m(self, object_id: int, point: LatLon) -> float:
        geometry = self._geometry
        # для дорожного сегмента считаем расстояние до самой дороги
        if geometry is not None and 0 <= object_id < geometry.segment_count and geometry.length_m(object_id) > 0:
            return geometry.project(object_id, point).distance_m

        min_lat, min_lon, max_lat, max_lon = self._bounds[object_id]
        # находим ближайшую точку ограничивающего прямоугольника
        lat = max(min_lat, min(point.lat, max_lat))
        lon = max(min_lon, min(point.lon, max_lon))
        # вычисляем расстояние до найденной точки в метрах
        _, distance = project_coordinates(point, lat, lon, lat, lon)
        return distance
