"""Привязка географических координат к дорожному графу.

Резолвер ищет кандидатов через пространственный индекс, проецирует точку на реальную
геометрию сегмента и определяет доступные направления движения для выбранного режима.
"""

import math
from dataclasses import dataclass

from parkly.routing.exceptions import SnapFailed
from parkly.routing.types import LatLon, TravelMode

from .csr import CsrGraph
from .spatial import SpatialIndex


@dataclass(frozen=True, slots=True)
class Snap:
    """Результат привязки координаты к дорожному сегменту.

    Attributes:
        segment_index: Индекс сегмента.
        position_m: Позиция вдоль геометрии от начала сегмента.
        length_m: Полная длина сегмента.
        location: Координаты проекции.
        snap_distance_m: Расстояние от исходной точки до проекции.
        forward_edge_id: Ребро в прямом направлении или `None`.
        backward_edge_id: Ребро в обратном направлении или `None`.

    Examples:
        >>> snap = resolver.resolve(point, TravelMode.DRIVING)
        >>> snap.forward_edge_id is not None
        True
    """

    segment_index: int
    position_m: float
    length_m: float
    location: LatLon
    snap_distance_m: float
    forward_edge_id: int | None
    backward_edge_id: int | None

    @property
    def fraction(self) -> float:
        """Возвращает позицию вдоль сегмента в долях длины.

        Returns:
            Число от 0 до 1.
        """
        if self.length_m == 0.0:
            return 0.0
        return self.position_m / self.length_m


class GraphResolver:
    """Привязывает координаты к ближайшему доступному сегменту.

    Резолвер получает кандидатов из R-tree, но окончательный выбор делает
    по реальной геометрии и доступности режима. Привязка не ограничивается
    ближайшей вершиной: позиция может находиться внутри сегмента.

    Args:
        graph: CSR-граф.
        spatial_index: Пространственный индекс сегментов.
        search_radius_m: Радиус поиска кандидатов.
        max_snap_distance_m: Максимально допустимое расстояние до дороги.

    Examples:
        >>> resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry))
        >>> snap = resolver.resolve(LatLon(55.0, 37.0), TravelMode.WALKING)
    """

    def __init__(
        self,
        graph: CsrGraph,
        spatial_index: SpatialIndex,
        *,
        search_radius_m: float = 1_000.0,
        max_snap_distance_m: float = 500.0,
    ) -> None:
        """Сохраняет граф, индекс и ограничения привязки.

        Args:
            graph: CSR-граф.
            spatial_index: Пространственный индекс.
            search_radius_m: Радиус поиска кандидатов.
            max_snap_distance_m: Максимальное расстояние до дороги.
        """
        self._graph = graph
        self._index = spatial_index
        self._search_radius_m = max(search_radius_m, max_snap_distance_m)
        self._max_snap_distance_m = max_snap_distance_m

    def resolve(self, point: LatLon, mode: TravelMode) -> Snap:
        """Привязывает точку или поднимает ошибку.

        Args:
            point: Координаты.
            mode: Режим передвижения.

        Returns:
            Результат привязки :class:`Snap`.

        Raises:
            SnapFailed: Если в радиусе нет доступного сегмента.
        """
        snap = self.try_resolve(point, mode)
        if snap is None:
            raise SnapFailed(f"Не удалось привязать точку ({point.lat}, {point.lon}) к дорожной сети")
        return snap

    def try_resolve(self, point: LatLon, mode: TravelMode) -> Snap | None:
        """Пытается привязать точку без исключения.

        Args:
            point: Координаты.
            mode: Режим передвижения.

        Returns:
            :class:`Snap` или `None`, если привязка невозможна.
        """
        best: Snap | None = None
        for segment_index in self._index.candidates(point, radius_m=self._search_radius_m):
            candidate = self._evaluate(int(segment_index), point, mode)
            if candidate is None:
                continue
            if candidate.snap_distance_m > self._max_snap_distance_m:
                continue
            if best is None or candidate.snap_distance_m < best.snap_distance_m:
                best = candidate
        return best

    def _evaluate(self, segment_index: int, point: LatLon, mode: TravelMode) -> Snap | None:
        """Оценивает один сегмент как кандидат привязки.

        Args:
            segment_index: Индекс сегмента.
            point: Исходная точка.
            mode: Режим передвижения.

        Returns:
            :class:`Snap` или `None`, если сегмент недоступен в этом режиме.
        """
        forward_edge: int | None = None
        backward_edge: int | None = None
        for edge_id in self._graph.segment_edges(segment_index):
            if not math.isfinite(self._graph.edge_weight(edge_id, mode)):
                continue
            if bool(self._graph.reversed[edge_id]):
                backward_edge = edge_id
            else:
                forward_edge = edge_id

        if forward_edge is None and backward_edge is None:
            return None

        projection = self._graph.geometry.project(segment_index, point)
        return Snap(
            segment_index=segment_index,
            position_m=projection.position_m,
            length_m=self._graph.geometry.length_m(segment_index),
            location=projection.location,
            snap_distance_m=projection.distance_m,
            forward_edge_id=forward_edge,
            backward_edge_id=backward_edge,
        )
