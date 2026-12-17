"""Нейтральное описание дорожной сети, не зависящее от источника данных.

`RoadNetwork` можно построить вручную, из OSM XML или из другого загрузчика;
CSR-граф строится из этого представления.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from parkly.routing.types import LatLon, Polyline, TravelMode

type NodeKey = int | str
type SegmentKey = int | str


class RoadClass(StrEnum):
    """Класс дороги, не зависящий от формата источника.

    Значения соответствуют основным классам `highway` из OSM, но
    загрузчик другого формата может отобразить свои категории в эту шкалу.
    """

    MOTORWAY = "motorway"
    TRUNK = "trunk"
    PRIMARY = "primary"
    SECONDARY = "secondary"
    TERTIARY = "tertiary"
    RESIDENTIAL = "residential"
    LIVING_STREET = "living_street"
    SERVICE = "service"
    ROAD = "road"
    TRACK = "track"
    PATH = "path"
    FOOTWAY = "footway"
    PEDESTRIAN = "pedestrian"
    CYCLEWAY = "cycleway"
    STEPS = "steps"


@dataclass(frozen=True, slots=True)
class RoadNode:
    """Вершина дорожной сети.

    Attributes:
        key: Внешний идентификатор вершины.
        location: Координаты вершины.
    """

    key: NodeKey
    location: LatLon


@dataclass(frozen=True, slots=True)
class RoadSegment:
    """Сегмент дорожной сети между двумя вершинами.

    Геометрия задаётся в направлении `source -> target`. Доступность
    разделена по направлениям, потому что дорога может быть one-way для
    автомобилей и двусторонней для пешеходов.

    Attributes:
        key: Внешний идентификатор сегмента.
        source: Внешний ключ начальной вершины.
        target: Внешний ключ конечной вершины.
        geometry: Ломаная от `source` к `target`.
        road_class: Класс дороги.
        forward_access: Режимы, доступные в прямом направлении.
        backward_access: Режимы, доступные в обратном направлении.
        speed_limit_kph: Ограничение скорости или `None`.
        name: Название дороги или `None`.

    Raises:
        ValueError: Если геометрия короче двух точек или сегмент закрыт
            для всех режимов.

    Examples:
        >>> segment = RoadSegment(
        ...     key="way:1",
        ...     source=1,
        ...     target=2,
        ...     geometry=(a, b),
        ...     forward_access=frozenset(TravelMode),
        ...     backward_access=frozenset(TravelMode),
        ... )
    """

    key: SegmentKey
    source: NodeKey
    target: NodeKey
    geometry: Polyline
    road_class: RoadClass = RoadClass.ROAD
    forward_access: frozenset[TravelMode] = frozenset()
    backward_access: frozenset[TravelMode] = frozenset()
    speed_limit_kph: float | None = None
    name: str | None = None

    def __post_init__(self) -> None:
        """Проверяет базовые инварианты сегмента.

        Raises:
            ValueError: Если геометрия короче двух точек или нет доступных режимов.
        """
        if len(self.geometry) < 2:
            raise ValueError("RoadSegment требует минимум 2 точки")
        if not self.forward_access and not self.backward_access:
            raise ValueError("RoadSegment должен быть доступен хотя бы в одном направлении")

    @property
    def access(self) -> frozenset[TravelMode]:
        """Возвращает объединение режимов обоих направлений.

        Returns:
            Множество режимов, которым доступен сегмент хотя бы в одну сторону.
        """
        return self.forward_access | self.backward_access


@dataclass(frozen=True, slots=True)
class RoadNetwork:
    """Нейтральное описание дорожной сети.

    Attributes:
        nodes: Вершины сети.
        segments: Дорожные сегменты.
    """

    nodes: tuple[RoadNode, ...]
    segments: tuple[RoadSegment, ...]

    @classmethod
    def create(
        cls,
        nodes: Sequence[RoadNode],
        segments: Sequence[RoadSegment],
    ) -> RoadNetwork:
        """Создаёт сеть из последовательностей.

        Args:
            nodes: Вершины.
            segments: Сегменты.

        Returns:
            Дорожная сеть с кортежами внутри.
        """
        return cls(tuple(nodes), tuple(segments))

    def node_locations(self) -> Mapping[NodeKey, LatLon]:
        """Возвращает отображение ключей вершин в координаты.

        Returns:
            Неизменяемый словарь `ключ -> LatLon`.
        """
        return MappingProxyType({node.key: node.location for node in self.nodes})
