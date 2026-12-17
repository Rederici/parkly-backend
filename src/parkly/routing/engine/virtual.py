"""Виртуальные вершины для маршрутизации с середины дорожного сегмента.

Виртуальный граф надстраивается над неизменяемым CSR и добавляет временные
вершины и дуги для начальных, конечных и промежуточных точек привязки.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from parkly.routing.types import LatLon, Polyline

from .csr import CsrView, EdgeInfo, OutgoingEdges
from .resolver import Snap


@dataclass(frozen=True, slots=True)
class VirtualEdge:
    """Временная дуга виртуального графа.

    Дуга задаёт часть исходного сегмента между двумя позициями вдоль его
    геометрии. Направление кодируется сравнением `start_m` и `end_m`.

    Attributes:
        segment_index: Индекс исходного сегмента.
        start_m: Начало части вдоль геометрии сегмента.
        end_m: Конец части вдоль геометрии сегмента.
        length_m: Длина части в метрах.
        duration_s: Время прохождения в секундах.
    """

    segment_index: int
    start_m: float
    end_m: float
    length_m: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class VirtualNode:
    """Временная вершина на дорожном сегменте.

    Attributes:
        location: Координаты проекции.
        outgoing: Исходящие дуги виртуальной вершины.
    """

    location: LatLon
    outgoing: OutgoingEdges


@dataclass(frozen=True, slots=True)
class VirtualGraph:
    """Граф с виртуальными вершинами поверх CSR.

    Исходный граф не изменяется: базовые вершины и рёбра доступны как
    раньше, а виртуальные вершины добавляются с индексами
    `base.node_count + i`.

    Attributes:
        base: Исходное представление CSR-графа.
        nodes: Виртуальные вершины.
        edges: Виртуальные дуги.
        extra_outgoing: Дополнительные исходящие дуги базовых вершин.
    """

    base: CsrView
    nodes: tuple[VirtualNode, ...]
    edges: tuple[VirtualEdge, ...]
    extra_outgoing: Mapping[int, OutgoingEdges]

    @property
    def node_count(self) -> int:
        """Возвращает общее число вершин с виртуальными.

        Returns:
            Количество базовых и виртуальных вершин.
        """
        return self.base.node_count + len(self.nodes)

    @property
    def edge_count(self) -> int:
        """Возвращает общее число рёбер с виртуальными.

        Returns:
            Количество базовых и виртуальных рёбер.
        """
        return self.base.edge_count + len(self.edges)

    @property
    def max_speed_mps(self) -> float:
        """Возвращает верхний предел скорости базового графа.

        Returns:
            Максимальная скорость в м/с.
        """
        return self.base.max_speed_mps

    def outgoing(self, node: int) -> OutgoingEdges:
        """Возвращает исходящие рёбра вершины.

        Args:
            node: Индекс базовой или виртуальной вершины.

        Returns:
            Исходящие рёбра с учётом виртуальных дуг.
        """
        if node < self.base.node_count:
            extra = self.extra_outgoing.get(node)
            return self.base.outgoing(node) if extra is None else extra
        return self.nodes[node - self.base.node_count].outgoing

    def location(self, node: int) -> LatLon:
        """Возвращает координаты вершины.

        Args:
            node: Индекс базовой или виртуальной вершины.

        Returns:
            Координаты вершины.
        """
        if node < self.base.node_count:
            return self.base.location(node)
        return self.nodes[node - self.base.node_count].location

    def describe_edge(self, edge_id: int) -> EdgeInfo:
        """Описывает базовое или виртуальное ребро.

        Args:
            edge_id: Идентификатор ребра.

        Returns:
            :class:`EdgeInfo` для восстановления геометрии.
        """
        if edge_id < self.base.edge_count:
            return self.base.describe_edge(edge_id)
        edge = self.edges[edge_id - self.base.edge_count]
        return EdgeInfo(
            segment_index=edge.segment_index,
            start_m=edge.start_m,
            end_m=edge.end_m,
            length_m=edge.length_m,
            duration_s=edge.duration_s,
        )

    def slice_segment_geometry(self, segment_index: int, *, start_m: float, end_m: float) -> Polyline:
        """Возвращает часть геометрии сегмента от start_m до end_m в заданном направлении."""
        return self.base.geometry.slice(segment_index, start_m, end_m)


@dataclass(slots=True)
class _Arc:
    """Внутреннее представление дуги при сборке виртуального графа.

    Attributes:
        target: Конечная вершина.
        weight: Вес дуги.
        edge_id: Идентификатор виртуального ребра.
        length_m: Длина дуги.
    """

    target: int
    weight: float
    edge_id: int
    length_m: float


class VirtualGraphBuilder:
    """Строит виртуальные вершины и дуги для точек привязки.

    Один построитель может добавить несколько точек, в том числе на одном
    сегменте. Повторная точка с той же позицией переиспользует вершину.

    Args:
        base: Представление CSR-графа для выбранного режима.

    Examples:
        >>> builder = VirtualGraphBuilder(view)
        >>> source = builder.add(origin_snap)
        >>> target = builder.add(destination_snap)
        >>> graph = builder.build()
    """

    def __init__(self, base: CsrView) -> None:
        """Сохраняет базовый граф и очищает состояние сборки.

        Args:
            base: Представление CSR-графа.
        """
        self._base = base
        self._snaps: list[Snap] = []
        self._snap_nodes: dict[tuple[int, float], int] = {}
        self._arcs: list[list[_Arc]] = []
        self._edges: list[VirtualEdge] = []
        self._extra: dict[int, list[_Arc]] = {}

    def add(self, snap: Snap) -> int:
        """Добавляет точку привязки в виртуальный граф.

        Args:
            snap: Результат привязки координаты.

        Returns:
            Индекс виртуальной вершины; для совпадающей позиции возвращается
            уже созданная вершина.
        """
        key = (snap.segment_index, round(snap.position_m, 3))
        cached = self._snap_nodes.get(key)
        if cached is not None:
            return cached
        node = self._base.node_count + len(self._snaps)
        self._snaps.append(snap)
        self._snap_nodes[key] = node
        self._arcs.append([])
        return node

    def build(self) -> VirtualGraph:
        """Фиксирует виртуальный граф.

        Returns:
            :class:`VirtualGraph` с вершинами, дугами и дополнительными
            исходящими рёбрами базовых вершин.
        """
        for node, snap in enumerate(self._snaps):
            self._connect_position(self._base.node_count + node, snap)
        self._connect_same_segment()
        return VirtualGraph(
            base=self._base,
            nodes=tuple(
                VirtualNode(
                    location=snap.location,
                    outgoing=_outgoing(self._arcs[index]),
                )
                for index, snap in enumerate(self._snaps)
            ),
            edges=tuple(self._edges),
            extra_outgoing=MappingProxyType(
                {node: _combine(self._base.outgoing(node), arcs) for node, arcs in self._extra.items()}
            ),
        )

    def _connect_position(self, virtual_node: int, snap: Snap) -> None:
        """Создаёт дуги между точкой и концами сегмента.

        Args:
            virtual_node: Индекс виртуальной вершины.
            snap: Результат привязки.
        """
        length = snap.length_m
        if snap.forward_edge_id is not None:
            weight = float(self._base.weights[snap.forward_edge_id])
            remaining = length - snap.position_m
            self._arc(
                virtual_node, snap.segment_index, snap.position_m, length, remaining, weight, _ratio(remaining, length)
            )
            source = self._base.segment_source(snap.segment_index)
            self._arc(
                source,
                snap.segment_index,
                0.0,
                snap.position_m,
                snap.position_m,
                weight,
                _ratio(snap.position_m, length),
                target=virtual_node,
            )

        if snap.backward_edge_id is not None:
            weight = float(self._base.weights[snap.backward_edge_id])
            target = self._base.segment_target(snap.segment_index)
            self._arc(
                virtual_node,
                snap.segment_index,
                snap.position_m,
                0.0,
                snap.position_m,
                weight,
                _ratio(snap.position_m, length),
            )
            self._arc(
                target,
                snap.segment_index,
                length,
                snap.position_m,
                length - snap.position_m,
                weight,
                _ratio(length - snap.position_m, length),
                target=virtual_node,
            )

    def _connect_same_segment(self) -> None:
        """Соединяет виртуальные точки на одном сегменте.

        Соседние позиции соединяются в обоих разрешённых направлениях. Это
        позволяет корректно ехать между точками без обхода через концы сегмента.
        """
        groups: dict[int, list[tuple[float, int, Snap]]] = {}
        for node, snap in enumerate(self._snaps):
            groups.setdefault(snap.segment_index, []).append((snap.position_m, self._base.node_count + node, snap))

        for positions in groups.values():
            if len(positions) < 2:
                continue
            positions.sort(key=lambda item: item[0])
            for (start_m, start_node, snap), (end_m, end_node, _) in zip(positions, positions[1:], strict=False):
                length = snap.length_m
                if snap.forward_edge_id is not None:
                    weight = float(self._base.weights[snap.forward_edge_id])
                    self._arc(
                        start_node,
                        snap.segment_index,
                        start_m,
                        end_m,
                        end_m - start_m,
                        weight,
                        _ratio(end_m - start_m, length),
                        target=end_node,
                    )
                if snap.backward_edge_id is not None:
                    weight = float(self._base.weights[snap.backward_edge_id])
                    self._arc(
                        end_node,
                        snap.segment_index,
                        end_m,
                        start_m,
                        end_m - start_m,
                        weight,
                        _ratio(end_m - start_m, length),
                        target=start_node,
                    )

    def _arc(
        self,
        source: int,
        segment_index: int,
        start_m: float,
        end_m: float,
        length_m: float,
        total_weight: float,
        ratio: float,
        *,
        target: int | None = None,
    ) -> None:
        """Добавляет виртуальную дугу.

        Args:
            source: Начальная вершина.
            segment_index: Исходный сегмент.
            start_m: Начало части вдоль геометрии.
            end_m: Конец части вдоль геометрии.
            length_m: Длина части.
            total_weight: Полный вес исходного ребра.
            ratio: Доля ребра, приходящаяся на дугу.
            target: Конечная вершина; если не задана, выводится из позиции.
        """
        if target is None:
            target = self._endpoint(segment_index, end_m)
        edge_id = self._base.edge_count + len(self._edges)
        duration = total_weight * ratio
        self._edges.append(
            VirtualEdge(
                segment_index=segment_index,
                start_m=start_m,
                end_m=end_m,
                length_m=length_m,
                duration_s=duration,
            )
        )
        arc = _Arc(target=target, weight=duration, edge_id=edge_id, length_m=length_m)
        if source >= self._base.node_count:
            self._arcs[source - self._base.node_count].append(arc)
        else:
            self._extra.setdefault(source, []).append(arc)

    def _endpoint(self, segment_index: int, end_m: float) -> int:
        """Определяет базовую вершину на конце сегмента.

        Args:
            segment_index: Индекс сегмента.
            end_m: Позиция вдоль геометрии.

        Returns:
            Индекс начальной или конечной вершины сегмента.

        Raises:
            ValueError: Если позиция находится внутри сегмента без явной цели.
        """
        length = self._base.geometry.length_m(segment_index)
        if end_m <= 0.0:
            return self._base.segment_source(segment_index)
        if end_m >= length:
            return self._base.segment_target(segment_index)
        raise ValueError("Промежуточная точка должна иметь явную цель")


def _ratio(part: float, total: float) -> float:
    """Возвращает долю части от общей длины.

    Args:
        part: Длина части.
        total: Общая длина.

    Returns:
        Доля от 0 до 1; 0 при нулевой общей длине.
    """
    if total <= 0.0:
        return 0.0
    return max(0.0, part) / total


def _outgoing(arcs: list[_Arc]) -> OutgoingEdges:
    """Собирает дуги в массивы :class:`OutgoingEdges`.

    Args:
        arcs: Виртуальные дуги.

    Returns:
        Набор исходящих рёбер.
    """
    if not arcs:
        return _empty()
    return OutgoingEdges(
        targets=np.asarray([arc.target for arc in arcs], dtype=np.int32),
        weights=np.asarray([arc.weight for arc in arcs], dtype=np.float64),
        edge_ids=np.asarray([arc.edge_id for arc in arcs], dtype=np.int32),
        lengths_m=np.asarray([arc.length_m for arc in arcs], dtype=np.float64),
    )


def _combine(base: OutgoingEdges, arcs: list[_Arc]) -> OutgoingEdges:
    """Объединяет базовые и виртуальные исходящие рёбра.

    Args:
        base: Исходящие рёбра базовой вершины.
        arcs: Дополнительные виртуальные дуги.

    Returns:
        Объединённый набор рёбер.
    """
    extra = _outgoing(arcs)
    return OutgoingEdges(
        targets=np.concatenate((base.targets, extra.targets)).astype(np.int32),
        weights=np.concatenate((base.weights, extra.weights)).astype(np.float64),
        edge_ids=np.concatenate((base.edge_ids, extra.edge_ids)).astype(np.int32),
        lengths_m=np.concatenate((base.lengths_m, extra.lengths_m)).astype(np.float64),
    )


def _empty() -> OutgoingEdges:
    """Создаёт пустой набор исходящих рёбер.

    Returns:
        Массивы нулевой длины.
    """
    return OutgoingEdges(
        targets=np.empty(0, dtype=np.int32),
        weights=np.empty(0, dtype=np.float64),
        edge_ids=np.empty(0, dtype=np.int32),
        lengths_m=np.empty(0, dtype=np.float64),
    )
