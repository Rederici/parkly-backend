"""Построение матриц времени и расстояний между наборами координат.

Для каждого источника выполняется один поиск Dijkstra по общему виртуальному графу,
поэтому отдельные запросы для каждой пары source-target не нужны.
"""

from collections.abc import Sequence
from datetime import timedelta

from parkly.routing.types import LatLon, Matrix, TravelCost, TravelMode

from .config import RoutingConfig
from .csr import CsrGraph, CsrView
from .pathfinding import SearchResult, dijkstra
from .resolver import GraphResolver, Snap
from .virtual import VirtualGraphBuilder


class MatrixBuilder:
    """Построитель матриц времени и расстояний.

    Args:
        graph: CSR-граф.
        resolver: Резолвер координат.
        config: Настройки движка.
    """

    def __init__(self, graph: CsrGraph, resolver: GraphResolver, config: RoutingConfig) -> None:
        """Сохраняет зависимости построителя.

        Args:
            graph: CSR-граф.
            resolver: Резолвер координат.
            config: Настройки движка.
        """
        self._graph = graph
        self._resolver = resolver
        self._config = config

    def build(
        self,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        mode: TravelMode,
        *,
        view: CsrView,
    ) -> Matrix:
        """Строит матрицу между источниками и целями.

        Все координаты привязываются один раз, затем для каждого источника
        запускается один Dijkstra с множеством целей.

        Args:
            sources: Начальные точки.
            targets: Конечные точки.
            mode: Режим передвижения.
            view: Представление графа с актуальными весами.

        Returns:
            Матрица стоимостей; недостижимые пары содержат `None`.

        Raises:
            ValueError: Если один из наборов пуст.
            SnapFailed: Если координату не удалось привязать.
        """
        if not sources or not targets:
            raise ValueError("sources и targets не должны быть пустыми")

        builder = VirtualGraphBuilder(view)
        source_nodes: dict[LatLon, int] = {}
        target_nodes: dict[LatLon, int] = {}
        snaps: dict[LatLon, Snap] = {}

        for point in (*sources, *targets):
            if point not in snaps:
                snaps[point] = self._resolver.resolve(point, mode)
        for point in sources:
            source_nodes[point] = builder.add(snaps[point])
        for point in targets:
            target_nodes[point] = builder.add(snaps[point])

        virtual = builder.build()
        target_set = set(target_nodes.values())
        rows: list[list[TravelCost | None]] = []

        for source in sources:
            result = dijkstra(virtual, source_nodes[source], targets=target_set)
            rows.append([_travel_cost(result, target_nodes[target]) for target in targets])

        return Matrix.from_table(sources, targets, rows)


def _travel_cost(result: SearchResult, target: int) -> TravelCost | None:
    """Преобразует результат поиска в доменную стоимость.

    Args:
        result: Результат Dijkstra.
        target: Индекс целевой вершины.

    Returns:
        :class:`TravelCost` или `None`, если цель недостижима.
    """
    if not result.reached(target):
        return None
    return TravelCost(
        duration=timedelta(seconds=float(result.costs[target])),
        distance_m=float(result.distances[target]),
    )
