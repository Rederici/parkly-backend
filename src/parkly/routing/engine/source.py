from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from parkly.routing.types import LatLon, Polyline, TravelMode

type NodeKey = int | str
type SegmentKey = int | str


class RoadClass(StrEnum):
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
    key: NodeKey
    location: LatLon


@dataclass(frozen=True, slots=True)
class RoadSegment:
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
        if len(self.geometry) < 2:
            raise ValueError("RoadSegment требует минимум 2 точки")
        if not self.forward_access and not self.backward_access:
            raise ValueError("RoadSegment должен быть доступен хотя бы в одном направлении")

    @property
    def access(self) -> frozenset[TravelMode]:
        return self.forward_access | self.backward_access


@dataclass(frozen=True, slots=True)
class RoadNetwork:
    nodes: tuple[RoadNode, ...]
    segments: tuple[RoadSegment, ...]

    @classmethod
    def create(
        cls,
        nodes: Sequence[RoadNode],
        segments: Sequence[RoadSegment],
    ) -> RoadNetwork:
        return cls(tuple(nodes), tuple(segments))

    def node_locations(self) -> Mapping[NodeKey, LatLon]:
        return MappingProxyType({node.key: node.location for node in self.nodes})
