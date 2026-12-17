"""Компактное хранение дорожного графа в формате CSR.

`CsrGraph` хранит топологию и атрибуты рёбер, а `CsrView` предоставляет
алгоритмам поиска единый интерфейс доступа к графу с весами выбранного режима.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from parkly.routing.exceptions import UnsupportedTravelMode
from parkly.routing.types import LatLon, TravelMode

from .geometry import FloatArray, GeometryStore, IntArray
from .source import SegmentKey


@dataclass(frozen=True, slots=True)
class OutgoingEdges:
    """Набор исходящих рёбер вершины.

    Массивы являются срезами массивов графа, поэтому обход не создаёт объектов
    на каждое ребро. Все массивы имеют одинаковую длину.

    Attributes:
        targets: Индексы конечных вершин.
        weights: Веса/стоимости рёбер.
        edge_ids: Идентификаторы рёбер в CSR.
        lengths_m: Длины рёбер в метрах.
    """

    targets: IntArray
    weights: FloatArray
    edge_ids: IntArray
    lengths_m: FloatArray

    def __len__(self) -> int:
        """Возвращает количество исходящих рёбер.

        Returns:
            Число рёбер в наборе.
        """
        return len(self.targets)


@dataclass(frozen=True, slots=True)
class EdgeInfo:
    """Описание traversed-ребра для восстановления геометрии.

    Направление движения кодируется значениями `start_m` и `end_m`:
    если `start_m < end_m`, ребро идёт вдоль исходной геометрии сегмента,
    иначе — против неё.

    Attributes:
        segment_index: Плотный индекс сегмента в :class:`GeometryStore`.
        start_m: Начальная позиция вдоль исходной геометрии.
        end_m: Конечная позиция вдоль исходной геометрии.
        length_m: Длина проходимой части в метрах.
        duration_s: Время прохождения в секундах.
    """

    segment_index: int
    start_m: float
    end_m: float
    length_m: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class CsrGraph:
    """Неизменяемый дорожный граф в формате CSR.

    Для вершины `u` исходящие рёбра лежат в диапазоне
    `offsets[u]:offsets[u + 1]`. Верхние массивы (`targets`, `lengths_m`,
    `segment_ids`, `reversed`) имеют длину, равную количеству направленных рёбер.
    Геометрия хранится отдельно в `geometry`, а ребро ссылается на неё через
    `segment_ids`.

    Attributes:
        offsets: Смещения исходящих рёбер для каждой вершины.
        targets: Конечные вершины рёбер.
        edge_ids: Идентификаторы рёбер; совпадают с индексами CSR.
        edge_sources: Начальные вершины рёбер.
        segment_ids: Индекс сегмента для каждого ребра.
        reversed: Идёт ли ребро против геометрии сегмента.
        lengths_m: Длины рёбер в метрах.
        weights: Времена прохождения по режимам передвижения.
        max_speed_mps: Максимальная скорость каждого режима.
        geometry: Хранилище геометрии сегментов.
        node_lat: Широты вершин.
        node_lon: Долготы вершин.
        segment_keys: Внешние идентификаторы сегментов.
        segment_sources: Начальные вершины сегментов.
        segment_targets: Конечные вершины сегментов.
        segment_edge_offsets: Смещения рёбер по сегментам.
        segment_edge_ids: Идентификаторы рёбер, сгруппированные по сегментам.
        access_mask: Битмаска доступных режимов для каждого ребра.
        mode_bits: Соответствие режима и бита в `access_mask`.
        road_classes: Коды классов дорог.
        speed_limits_kph: Ограничения скорости в км/ч.

    Examples:
        >>> graph = build_graph(network)
        >>> graph.node_count > 0
        True
        >>> view = graph.view(TravelMode.WALKING)
        >>> view.outgoing(0).targets
        array([...], dtype=int32)
    """

    offsets: IntArray
    targets: IntArray
    edge_ids: IntArray
    edge_sources: IntArray
    segment_ids: IntArray
    reversed: NDArray[np.bool_]
    lengths_m: FloatArray
    weights: Mapping[TravelMode, FloatArray]
    max_speed_mps: Mapping[TravelMode, float]
    geometry: GeometryStore
    node_lat: FloatArray
    node_lon: FloatArray
    segment_keys: tuple[SegmentKey, ...]
    segment_sources: IntArray
    segment_targets: IntArray
    segment_edge_offsets: IntArray
    segment_edge_ids: IntArray
    access_mask: NDArray[np.uint32]
    mode_bits: Mapping[TravelMode, int]
    road_classes: NDArray[np.int8]
    speed_limits_kph: FloatArray

    @property
    def node_count(self) -> int:
        """Возвращает количество вершин графа.

        Returns:
            Число вершин.
        """
        return len(self.node_lat)

    @property
    def edge_count(self) -> int:
        """Возвращает количество направленных рёбер.

        Returns:
            Число рёбер в CSR.
        """
        return len(self.targets)

    @property
    def segment_count(self) -> int:
        """Возвращает количество дорожных сегментов.

        Returns:
            Число сегментов, для которых хранится геометрия.
        """
        return len(self.segment_keys)

    def view(self, mode: TravelMode, *, weights: FloatArray | None = None) -> CsrView:
        """Создаёт представление графа с весами выбранного режима.

        Args:
            mode: Режим передвижения.
            weights: Необязательный массив весов длиной `edge_count`. Позволяет
                подключить динамические поправки без пересборки графа.

        Returns:
            :class:`CsrView` с выбранными весами.

        Raises:
            UnsupportedTravelMode: Если режим отсутствует в графе.
            ValueError: Если длина массива весов не совпадает или есть отрицательные веса.

        Examples:
            >>> view = graph.view(TravelMode.DRIVING)
            >>> traffic_weights = graph.weights[TravelMode.DRIVING] * 1.5
            >>> congested = graph.view(TravelMode.DRIVING, weights=traffic_weights)
        """
        try:
            base_weights = self.weights[mode]
            max_speed_mps = self.max_speed_mps[mode]
        except KeyError:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом") from None
        if weights is not None and len(weights) != self.edge_count:
            raise ValueError("Массив весов должен содержать по одному значению на ребро")
        if weights is not None and np.any(weights < 0.0):
            raise ValueError("Веса рёбер не могут быть отрицательными")
        return CsrView(
            graph=self,
            mode=mode,
            weights=base_weights if weights is None else weights,
            max_speed_mps=max_speed_mps if weights is None else self._max_speed_mps(weights),
        )

    def _max_speed_mps(self, weights: FloatArray) -> float:
        # Динамические веса могут быть быстрее базовых, поэтому эвристика
        # должна опираться на фактический верхний предел скорости.
        """Оценивает верхний предел скорости для набора весов.

        Эвристика A* должна быть допустимой, поэтому при динамических весах
        максимальная скорость выводится из фактических времён прохождения.

        Args:
            weights: Веса рёбер в секундах.

        Returns:
            Верхний предел скорости в м/с. `inf`, если есть ребро с нулевым временем.
        """
        if np.any(weights == 0.0):
            return float("inf")
        finite = np.isfinite(weights)
        if not np.any(finite):
            return 0.0
        return float(np.max(self.lengths_m[finite] / weights[finite]))

    def location(self, node: int) -> LatLon:
        """Возвращает координаты вершины.

        Args:
            node: Индекс вершины.

        Returns:
            Координаты вершины в :class:`LatLon`.
        """
        return LatLon(float(self.node_lat[node]), float(self.node_lon[node]))

    def segment_edges(self, segment_index: int) -> tuple[int, ...]:
        """Возвращает направленные рёбра сегмента.

        Args:
            segment_index: Плотный индекс сегмента.

        Returns:
            Кортеж идентификаторов рёбер: прямое и/или обратное направление.
        """
        start = int(self.segment_edge_offsets[segment_index])
        end = int(self.segment_edge_offsets[segment_index + 1])
        return tuple(int(edge_id) for edge_id in self.segment_edge_ids[start:end])

    def accessible_segment_edges(self, segment_index: int, mode: TravelMode) -> tuple[int | None, int | None]:
        """Возвращает доступные по базовым весам рёбра: сначала прямое, затем обратное."""
        forward_edge: int | None = None
        backward_edge: int | None = None
        for edge_id in self.segment_edges(segment_index):
            if not math.isfinite(self.edge_weight(edge_id, mode)):
                continue
            if bool(self.reversed[edge_id]):
                backward_edge = edge_id
            else:
                forward_edge = edge_id
        return forward_edge, backward_edge

    def edge_weight(self, edge_id: int, mode: TravelMode) -> float:
        """Возвращает вес ребра для режима.

        Args:
            edge_id: Идентификатор ребра в CSR.
            mode: Режим передвижения.

        Returns:
            Вес ребра; `inf`, если ребро недоступно в этом режиме.

        Raises:
            UnsupportedTravelMode: Если режим отсутствует в графе.
        """
        try:
            return float(self.weights[mode][edge_id])
        except KeyError:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом") from None


@dataclass(frozen=True, slots=True)
class CsrView:
    """Представление CSR-графа для одного режима передвижения.

    Attributes:
        graph: Исходный граф.
        mode: Режим, для которого выбраны веса.
        weights: Массив весов длиной `edge_count`.
        max_speed_mps: Верхний предел скорости для эвристики A*.
    """

    graph: CsrGraph
    mode: TravelMode
    weights: FloatArray
    max_speed_mps: float

    @property
    def node_count(self) -> int:
        """Возвращает количество вершин.

        Returns:
            Число вершин графа.
        """
        return self.graph.node_count

    @property
    def edge_count(self) -> int:
        """Возвращает количество направленных рёбер.

        Returns:
            Число рёбер.
        """
        return self.graph.edge_count

    @property
    def geometry(self) -> GeometryStore:
        """Возвращает хранилище геометрии сегментов.

        Returns:
            :class:`GeometryStore` исходного графа.
        """
        return self.graph.geometry

    def outgoing(self, node: int) -> OutgoingEdges:
        """Возвращает исходящие рёбра вершины.

        Args:
            node: Индекс вершины.

        Returns:
            Срезы массивов CSR для исходящих рёбер.
        """
        start = int(self.graph.offsets[node])
        end = int(self.graph.offsets[node + 1])
        return OutgoingEdges(
            targets=self.graph.targets[start:end],
            weights=self.weights[start:end],
            edge_ids=self.graph.edge_ids[start:end],
            lengths_m=self.graph.lengths_m[start:end],
        )

    def location(self, node: int) -> LatLon:
        """Возвращает координаты вершины.

        Args:
            node: Индекс вершины.

        Returns:
            Координаты вершины.
        """
        return self.graph.location(node)

    def edge_source(self, edge_id: int) -> int:
        """Возвращает начальную вершину ребра.

        Args:
            edge_id: Идентификатор ребра.

        Returns:
            Индекс начальной вершины.
        """
        return int(self.graph.edge_sources[edge_id])

    def segment_source(self, segment_index: int) -> int:
        """Возвращает начальную вершину сегмента."""
        return int(self.graph.segment_sources[segment_index])

    def segment_target(self, segment_index: int) -> int:
        """Возвращает конечную вершину сегмента."""
        return int(self.graph.segment_targets[segment_index])

    def describe_edge(self, edge_id: int) -> EdgeInfo:
        """Описывает ребро для восстановления геометрии.

        Args:
            edge_id: Идентификатор ребра.

        Returns:
            :class:`EdgeInfo` с сегментом, диапазоном геометрии и временем.
        """
        segment_index = int(self.graph.segment_ids[edge_id])
        length = float(self.graph.lengths_m[edge_id])
        if bool(self.graph.reversed[edge_id]):
            start, end = length, 0.0
        else:
            start, end = 0.0, length
        return EdgeInfo(
            segment_index=segment_index,
            start_m=start,
            end_m=end,
            length_m=length,
            duration_s=float(self.weights[edge_id]),
        )

    def describe_edge_slice(self, edge_id: int, *, start_m: float, end_m: float) -> EdgeInfo:
        """Описывает часть направленного ребра между позициями вдоль сегмента."""
        segment_length_m = float(self.graph.lengths_m[edge_id])
        length_m = abs(end_m - start_m)
        fraction = 0.0 if segment_length_m <= 0.0 else length_m / segment_length_m
        return EdgeInfo(
            segment_index=int(self.graph.segment_ids[edge_id]),
            start_m=start_m,
            end_m=end_m,
            length_m=length_m,
            duration_s=float(self.weights[edge_id]) * fraction,
        )
