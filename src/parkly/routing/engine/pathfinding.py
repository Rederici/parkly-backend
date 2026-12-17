"""Алгоритмы поиска кратчайшего пути: Dijkstra и A*.

Алгоритмы работают с протоколом :class:`SearchGraph` и не зависят от CSR или R-tree.
Критерий оптимизации задаётся весами рёбер, а расстояние накапливается отдельно.
"""

import heapq
import math
from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from parkly.routing.types import LatLon

from .csr import OutgoingEdges
from .geo import haversine_m
from .geometry import FloatArray

type Int64Array = NDArray[np.int64]


class SearchGraph(Protocol):
    """Интерфейс графа, необходимый алгоритмам поиска.

    Протокол намеренно не зависит от CSR, R-tree или виртуального графа.
    """

    @property
    def node_count(self) -> int:
        """Возвращает количество вершин.

        Returns:
            Число вершин в графе.
        """
        ...

    @property
    def max_speed_mps(self) -> float:
        """Возвращает верхний предел скорости.

        Returns:
            Максимальная скорость в м/с для построения допустимой эвристики.
        """
        ...

    def outgoing(self, node: int) -> OutgoingEdges:
        """Возвращает исходящие рёбра вершины.

        Args:
            node: Индекс вершины.

        Returns:
            Набор исходящих рёбер.
        """
        ...

    def location(self, node: int) -> LatLon:
        """Возвращает координаты вершины.

        Args:
            node: Индекс вершины.

        Returns:
            Координаты вершины.
        """
        ...


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Результат поиска пути.

    Attributes:
        source: Индекс начальной вершины.
        costs: Стоимости достижения вершин.
        distances: Накопленные расстояния в метрах.
        predecessors: Предыдущая вершина для каждой достигнутой.
        predecessor_edges: Ребро, по которому пришли в вершину.
    """

    source: int
    costs: FloatArray
    distances: FloatArray
    predecessors: Int64Array
    predecessor_edges: Int64Array

    def reached(self, node: int) -> bool:
        """Проверяет, достижима ли вершина.

        Args:
            node: Индекс вершины.

        Returns:
            `True`, если стоимость конечна.
        """
        return math.isfinite(float(self.costs[node]))

    def path_edges(self, target: int) -> tuple[int, ...]:
        """Восстанавливает последовательность рёбер пути.

        Args:
            target: Индекс целевой вершины.

        Returns:
            Идентификаторы рёбер от источника до цели; пустой кортеж, если путь
            не найден или источник совпадает с целью.
        """
        if not self.reached(target):
            return ()
        edges: list[int] = []
        node = target
        while node != self.source:
            edge = int(self.predecessor_edges[node])
            if edge < 0:
                return ()
            edges.append(edge)
            node = int(self.predecessors[node])
        edges.reverse()
        return tuple(edges)


def dijkstra(
    graph: SearchGraph,
    source: int,
    *,
    targets: Collection[int] | None = None,
    max_cost: float = math.inf,
) -> SearchResult:
    """Ищет кратчайшие пути от одной вершины.

    Поддерживает одну или несколько целей и ограничение максимальной
    стоимости. Если цели не заданы, обход продолжается до исчерпания
    очереди или `max_cost`.

    Args:
        graph: Граф с исходящими рёбрами.
        source: Начальная вершина.
        targets: Необязательные целевые вершины.
        max_cost: Максимальная допустимая стоимость пути.

    Returns:
        :class:`SearchResult` с массивами стоимостей и предшественников.

    Examples:
        >>> result = dijkstra(view, source, targets={target})
        >>> result.reached(target)
        True
    """
    costs, distances, predecessors, predecessor_edges = _new_search(graph)
    costs[source] = 0.0
    distances[source] = 0.0
    remaining = None if targets is None else set(targets)
    if remaining is not None:
        remaining.discard(source)
        if not remaining:
            return _result(source, costs, distances, predecessors, predecessor_edges)

    heap: list[tuple[float, int]] = [(0.0, source)]
    while heap:
        cost, node = heapq.heappop(heap)
        if cost > costs[node]:
            continue
        if cost > max_cost:
            break
        if remaining is not None:
            remaining.discard(node)
            if not remaining:
                break
        outgoing = graph.outgoing(node)
        for edge in range(len(outgoing)):
            weight = float(outgoing.weights[edge])
            if not math.isfinite(weight):
                continue
            next_cost = cost + weight
            if next_cost > max_cost:
                continue
            target = int(outgoing.targets[edge])
            if next_cost < costs[target]:
                costs[target] = next_cost
                distances[target] = distances[node] + float(outgoing.lengths_m[edge])
                predecessors[target] = node
                predecessor_edges[target] = int(outgoing.edge_ids[edge])
                heapq.heappush(heap, (next_cost, target))

    return _result(source, costs, distances, predecessors, predecessor_edges)


def a_star(
    graph: SearchGraph,
    source: int,
    target: int,
    *,
    max_cost: float = math.inf,
) -> SearchResult:
    """Ищет кратчайший путь между двумя вершинами алгоритмом A*.

    Эвристика — расстояние по прямой, делённое на верхний предел скорости.
    Она допустима и согласована для неотрицательных весов.

    Args:
        graph: Граф с исходящими рёбрами.
        source: Начальная вершина.
        target: Целевая вершина.
        max_cost: Максимальная допустимая стоимость пути.

    Returns:
        :class:`SearchResult`; если путь не найден, стоимость цели бесконечна.

    Examples:
        >>> result = a_star(view, source, target)
        >>> result.path_edges(target)
        (0, 4, 7)
    """
    costs, distances, predecessors, predecessor_edges = _new_search(graph)
    costs[source] = 0.0
    distances[source] = 0.0
    target_location = graph.location(target)
    heap: list[tuple[float, float, int]] = [(0.0, 0.0, source)]

    while heap:
        _, cost, node = heapq.heappop(heap)
        if cost > costs[node]:
            continue
        if node == target:
            break
        if cost > max_cost:
            break
        outgoing = graph.outgoing(node)
        for edge in range(len(outgoing)):
            weight = float(outgoing.weights[edge])
            if not math.isfinite(weight):
                continue
            next_cost = cost + weight
            if next_cost > max_cost:
                continue
            next_node = int(outgoing.targets[edge])
            if next_cost < costs[next_node]:
                costs[next_node] = next_cost
                distances[next_node] = distances[node] + float(outgoing.lengths_m[edge])
                predecessors[next_node] = node
                predecessor_edges[next_node] = int(outgoing.edge_ids[edge])
                estimate = next_cost + heuristic(graph, next_node, target_location)
                heapq.heappush(heap, (estimate, next_cost, next_node))

    return _result(source, costs, distances, predecessors, predecessor_edges)


def heuristic(graph: SearchGraph, node: int, target_location: LatLon) -> float:
    """Оценивает оставшееся время пути до цели.

    Args:
        graph: Граф с координатами вершин.
        node: Текущая вершина.
        target_location: Координаты цели.

    Returns:
        Нижняя оценка времени в секундах.
    """
    if graph.max_speed_mps <= 0.0:
        return 0.0
    return haversine_m(graph.location(node), target_location) / graph.max_speed_mps


def _new_search(graph: SearchGraph) -> tuple[FloatArray, FloatArray, Int64Array, Int64Array]:
    """Создаёт массивы состояния поиска.

    Args:
        graph: Граф, для которого выполняется поиск.

    Returns:
        Кортеж `(costs, distances, predecessors, predecessor_edges)`.
    """
    shape = graph.node_count
    return (
        np.full(shape, np.inf, dtype=np.float64),
        np.full(shape, np.inf, dtype=np.float64),
        np.full(shape, -1, dtype=np.int64),
        np.full(shape, -1, dtype=np.int64),
    )


def _result(
    source: int,
    costs: FloatArray,
    distances: FloatArray,
    predecessors: Int64Array,
    predecessor_edges: Int64Array,
) -> SearchResult:
    """Фиксирует массивы результата и создаёт :class:`SearchResult`.

    Args:
        source: Начальная вершина.
        costs: Стоимости достижения.
        distances: Расстояния.
        predecessors: Предшествующие вершины.
        predecessor_edges: Предшествующие рёбра.

    Returns:
        Неизменяемый результат поиска.
    """
    costs.flags.writeable = False
    distances.flags.writeable = False
    predecessors.flags.writeable = False
    predecessor_edges.flags.writeable = False
    return SearchResult(source, costs, distances, predecessors, predecessor_edges)
