"""Построение CSR-графа из нейтрального описания дорожной сети.

Модуль не знает, откуда пришли данные (OSM, синтетический граф или другая система):
на вход подаётся :class:`RoadNetwork`, на выходе получается неизменяемый :class:`CsrGraph`.
"""

from collections.abc import Mapping
from types import MappingProxyType

import numpy as np

from parkly.routing.types import TravelMode

from .csr import CsrGraph
from .geometry import GeometryStore
from .profiles import DEFAULT_PROFILES, TravelProfiles
from .source import NodeKey, RoadClass, RoadNetwork

ROAD_CLASS_ORDER: tuple[RoadClass, ...] = tuple(RoadClass)
_ROAD_CLASS_CODES: Mapping[RoadClass, int] = MappingProxyType(
    {road_class: code for code, road_class in enumerate(ROAD_CLASS_ORDER)}
)


def build_graph(
    network: RoadNetwork,
    profiles: TravelProfiles = DEFAULT_PROFILES,
) -> CsrGraph:
    """Строит неизменяемый CSR-граф из описания дорожной сети.

    Для каждого сегмента создаются направленные рёбра: прямое ребро идёт от
    `source` к `target`, обратное — наоборот. Ребро создаётся только для тех
    режимов, которым разрешено движение в соответствующем направлении.

    Args:
        network: Нейтральное описание дорожных узлов и сегментов.
        profiles: Профили режимов передвижения. По умолчанию используются
            `DRIVING` и `WALKING`.

    Returns:
        Готовый CSR-граф с топологией, весами по режимам и ссылками на геометрию.

    Raises:
        ValueError: Если сеть пуста, содержит дублирующиеся идентификаторы,
            ссылается на отсутствующую вершину или не содержит ни одного ребра.

    Examples:
        >>> graph = build_graph(network)
        >>> view = graph.view(TravelMode.DRIVING)
        >>> view.outgoing(0).targets.shape
        (2,)
    """
    if not network.nodes:
        raise ValueError("Дорожная сеть не содержит вершин")
    if not network.segments:
        raise ValueError("Дорожная сеть не содержит сегментов")

    node_index = _index_nodes(network)
    all_keys = [segment.key for segment in network.segments]
    if len(set(all_keys)) != len(all_keys):
        raise ValueError("Дублирующийся идентификатор дорожного сегмента")
    geometry = GeometryStore([segment.geometry for segment in network.segments])
    mode_bits = {mode: 1 << index for index, mode in enumerate(profiles.modes)}
    mode_times = {mode: _edge_times(geometry, network, profiles, mode) for mode in profiles.modes}

    sources: list[int] = []
    targets: list[int] = []
    segment_ids: list[int] = []
    reversed_flags: list[bool] = []
    lengths: list[float] = []
    access_masks: list[int] = []
    road_classes: list[int] = []
    speed_limits: list[float] = []
    weights: dict[TravelMode, list[float]] = {mode: [] for mode in profiles.modes}

    segment_sources = []
    segment_targets = []
    segment_keys = []

    for segment_index, segment in enumerate(network.segments):
        source = _require_node(node_index, segment.source)
        target = _require_node(node_index, segment.target)
        segment_sources.append(source)
        segment_targets.append(target)
        segment_keys.append(segment.key)
        length = geometry.length_m(segment_index)

        if segment.forward_access:
            _append_edge(
                sources=sources,
                targets=targets,
                segment_ids=segment_ids,
                reversed_flags=reversed_flags,
                lengths=lengths,
                access_masks=access_masks,
                road_classes=road_classes,
                speed_limits=speed_limits,
                weights=weights,
                source=source,
                target=target,
                segment_index=segment_index,
                is_reversed=False,
                access=segment.forward_access,
                length=length,
                mode_times=mode_times,
                mode_bits=mode_bits,
                road_class=segment.road_class,
                speed_limit=segment.speed_limit_kph,
            )
        if segment.backward_access:
            _append_edge(
                sources=sources,
                targets=targets,
                segment_ids=segment_ids,
                reversed_flags=reversed_flags,
                lengths=lengths,
                access_masks=access_masks,
                road_classes=road_classes,
                speed_limits=speed_limits,
                weights=weights,
                source=target,
                target=source,
                segment_index=segment_index,
                is_reversed=True,
                access=segment.backward_access,
                length=length,
                mode_times=mode_times,
                mode_bits=mode_bits,
                road_class=segment.road_class,
                speed_limit=segment.speed_limit_kph,
            )

    if not sources:
        raise ValueError("Дорожная сеть не содержит доступных направленных рёбер")

    return _assemble_graph(
        node_lat=[node.location.lat for node in network.nodes],
        node_lon=[node.location.lon for node in network.nodes],
        geometry=geometry,
        sources=sources,
        targets=targets,
        segment_ids=segment_ids,
        reversed_flags=reversed_flags,
        lengths=lengths,
        access_masks=access_masks,
        road_classes=road_classes,
        speed_limits=speed_limits,
        weights=weights,
        mode_bits=mode_bits,
        max_speed_mps={mode: profiles.get(mode).max_speed_mps for mode in profiles.modes},
        segment_keys=segment_keys,
        segment_sources=segment_sources,
        segment_targets=segment_targets,
    )


def _index_nodes(network: RoadNetwork) -> dict[NodeKey, int]:
    """Сопоставляет внешние идентификаторы узлов и индексы CSR.

    Args:
        network: Дорожная сеть с вершинами.

    Returns:
        Словарь `внешний ключ -> индекс вершины в CSR`.

    Raises:
        ValueError: Если идентификаторы вершин повторяются.
    """
    result: dict[NodeKey, int] = {}
    for index, node in enumerate(network.nodes):
        if node.key in result:
            raise ValueError(f"Дублирующийся идентификатор вершины: {node.key!r}")
        result[node.key] = index
    return result


def _require_node(index: Mapping[NodeKey, int], key: NodeKey) -> int:
    """Возвращает индекс вершины по внешнему ключу.

    Args:
        index: Результат :func:`_index_nodes`.
        key: Внешний идентификатор вершины.

    Returns:
        Плотный индекс вершины в графе.

    Raises:
        ValueError: Если вершина отсутствует в сети.
    """
    try:
        return index[key]
    except KeyError:
        raise ValueError(f"Сегмент ссылается на отсутствующую вершину: {key!r}") from None


def _edge_times(
    geometry: GeometryStore,
    network: RoadNetwork,
    profiles: TravelProfiles,
    mode: TravelMode,
) -> list[float]:
    """Считает время прохождения каждого сегмента для одного режима.

    Args:
        geometry: Хранилище геометрии сегментов.
        network: Дорожная сеть.
        profiles: Набор профилей передвижения.
        mode: Режим, для которого нужны времена.

    Returns:
        Список времён в секундах в порядке сегментов сети.
    """
    profile = profiles.get(mode)
    result: list[float] = []
    for segment_index, segment in enumerate(network.segments):
        speed_kph = profile.speed_kph(segment.road_class, segment.speed_limit_kph)
        result.append(geometry.length_m(segment_index) / (speed_kph / 3.6))
    return result


def _append_edge(
    *,
    sources: list[int],
    targets: list[int],
    segment_ids: list[int],
    reversed_flags: list[bool],
    lengths: list[float],
    access_masks: list[int],
    road_classes: list[int],
    speed_limits: list[float],
    weights: dict[TravelMode, list[float]],
    source: int,
    target: int,
    segment_index: int,
    is_reversed: bool,
    access: frozenset[TravelMode],
    length: float,
    mode_times: Mapping[TravelMode, list[float]],
    mode_bits: Mapping[TravelMode, int],
    road_class: RoadClass,
    speed_limit: float | None,
) -> None:
    """Добавляет одно направленное ребро во временные списки сборки.

    Args:
        sources: Источники рёбер.
        targets: Цели рёбер.
        segment_ids: Индексы сегментов для рёбер.
        reversed_flags: Признаки обратного направления.
        lengths: Длины рёбер в метрах.
        access_masks: Битмаски доступных режимов.
        road_classes: Коды классов дорог.
        speed_limits: Ограничения скорости.
        weights: Времена прохождения по режимам.
        source: Индекс начальной вершины.
        target: Индекс конечной вершины.
        segment_index: Индекс исходного сегмента.
        is_reversed: Идёт ли ребро против геометрии сегмента.
        access: Режимы, доступные в этом направлении.
        length: Длина ребра в метрах.
        mode_times: Времена сегментов по режимам.
        mode_bits: Бит режима для маски доступности.
        road_class: Класс дороги.
        speed_limit: Ограничение скорости в км/ч или `None`.
    """
    sources.append(source)
    targets.append(target)
    segment_ids.append(segment_index)
    reversed_flags.append(is_reversed)
    lengths.append(length)
    access_masks.append(sum(mode_bits[mode] for mode in access))
    road_classes.append(_ROAD_CLASS_CODES[road_class])
    speed_limits.append(speed_limit or 0.0)
    for mode in weights:
        weights[mode].append(mode_times[mode][segment_index] if mode in access else float("inf"))


def _assemble_graph(
    *,
    node_lat: list[float],
    node_lon: list[float],
    geometry: GeometryStore,
    sources: list[int],
    targets: list[int],
    segment_ids: list[int],
    reversed_flags: list[bool],
    lengths: list[float],
    access_masks: list[int],
    road_classes: list[int],
    speed_limits: list[float],
    weights: dict[TravelMode, list[float]],
    mode_bits: Mapping[TravelMode, int],
    max_speed_mps: Mapping[TravelMode, float],
    segment_keys: list[NodeKey],
    segment_sources: list[int],
    segment_targets: list[int],
) -> CsrGraph:
    """Собирает временные списки рёбер в массивы CSR.

    Args:
        node_lat: Широты вершин.
        node_lon: Долготы вершин.
        geometry: Хранилище геометрии сегментов.
        sources: Источники рёбер.
        targets: Цели рёбер.
        segment_ids: Индексы сегментов для рёбер.
        reversed_flags: Признаки обратного направления.
        lengths: Длины рёбер.
        access_masks: Битмаски доступных режимов.
        road_classes: Коды классов дорог.
        speed_limits: Ограничения скорости.
        weights: Времена прохождения по режимам.
        mode_bits: Биты режимов.
        max_speed_mps: Максимальные скорости режимов.
        segment_keys: Внешние идентификаторы сегментов.
        segment_sources: Начальные вершины сегментов.
        segment_targets: Конечные вершины сегментов.

    Returns:
        Неизменяемый CSR-граф.
    """
    source_array = np.asarray(sources, dtype=np.int32)
    order = np.argsort(source_array, kind="stable")

    def ordered(values: list[float] | list[int] | list[bool]) -> np.ndarray:
        """Упорядочивает временный список по порядку рёбер.

        Args:
            values: Значения атрибута для каждого ребра.

        Returns:
            Массив значений в порядке CSR.
        """
        return np.asarray(values)[order]

    sorted_sources = source_array[order]
    sorted_targets = ordered(targets).astype(np.int32)
    sorted_segments = ordered(segment_ids).astype(np.int32)
    counts = np.bincount(sorted_sources, minlength=len(node_lat))
    offsets = np.concatenate(([0], np.cumsum(counts))).astype(np.int32)

    segment_order = np.argsort(sorted_segments, kind="stable").astype(np.int32)
    segment_counts = np.bincount(sorted_segments, minlength=len(segment_keys))
    segment_offsets = np.concatenate(([0], np.cumsum(segment_counts))).astype(np.int32)

    sorted_weights = {mode: _freeze(np.asarray(values, dtype=np.float64)[order]) for mode, values in weights.items()}

    return CsrGraph(
        offsets=_freeze(offsets),
        targets=_freeze(sorted_targets),
        edge_ids=_freeze(np.arange(len(sorted_targets), dtype=np.int32)),
        edge_sources=_freeze(sorted_sources.astype(np.int32)),
        segment_ids=_freeze(sorted_segments),
        reversed=_freeze(np.asarray(reversed_flags)[order]),
        lengths_m=_freeze(np.asarray(lengths, dtype=np.float64)[order]),
        weights=MappingProxyType(sorted_weights),
        max_speed_mps=MappingProxyType(dict(max_speed_mps)),
        geometry=geometry,
        node_lat=_freeze(np.asarray(node_lat, dtype=np.float64)),
        node_lon=_freeze(np.asarray(node_lon, dtype=np.float64)),
        segment_keys=tuple(segment_keys),
        segment_sources=_freeze(np.asarray(segment_sources, dtype=np.int32)),
        segment_targets=_freeze(np.asarray(segment_targets, dtype=np.int32)),
        segment_edge_offsets=_freeze(segment_offsets),
        segment_edge_ids=_freeze(segment_order),
        access_mask=_freeze(np.asarray(access_masks, dtype=np.uint32)[order]),
        mode_bits=MappingProxyType(dict(mode_bits)),
        road_classes=_freeze(np.asarray(road_classes, dtype=np.int8)[order]),
        speed_limits_kph=_freeze(np.asarray(speed_limits, dtype=np.float64)[order]),
    )


def _freeze[T: np.generic](array: np.ndarray) -> np.ndarray:
    """Запрещает запись в numpy-массив и возвращает его.

    Args:
        array: Массив, который должен стать неизменяемым.

    Returns:
        Тот же массив с флагом `writeable=False`.
    """
    array.flags.writeable = False
    return array
