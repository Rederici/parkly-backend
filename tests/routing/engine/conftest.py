from collections.abc import Sequence
from datetime import timedelta

import pytest

from parkly.routing.engine import (
    LocalRoutingEngine,
    RoadClass,
    RoadNetwork,
    RoadNode,
    RoadSegment,
)
from parkly.routing.types import LatLon, TravelMode

BOTH = frozenset({TravelMode.DRIVING, TravelMode.WALKING})
DRIVING = frozenset({TravelMode.DRIVING})
WALKING = frozenset({TravelMode.WALKING})

A = LatLon(55.0000, 37.0000)
B = LatLon(55.0000, 37.0010)
C = LatLon(55.0000, 37.0020)
D = LatLon(55.0010, 37.0000)
E = LatLon(55.0010, 37.0010)
F = LatLon(55.0010, 37.0020)
G = LatLon(56.0000, 38.0000)

OCEAN = LatLon(0.0, 0.0)
FAR_FROM_ROADS_M = 5_000.0


def segment(
    key: str,
    source: str,
    target: str,
    geometry: tuple[LatLon, ...],
    *,
    road_class: RoadClass = RoadClass.RESIDENTIAL,
    speed_limit_kph: float | None = 30.0,
    forward: frozenset[TravelMode] = BOTH,
    backward: frozenset[TravelMode] = BOTH,
) -> RoadSegment:
    return RoadSegment(
        key=key,
        source=source,
        target=target,
        geometry=geometry,
        road_class=road_class,
        speed_limit_kph=speed_limit_kph,
        forward_access=forward,
        backward_access=backward,
    )


def network(nodes: dict[str, LatLon], segments: Sequence[RoadSegment]) -> RoadNetwork:
    return RoadNetwork.create(
        [RoadNode(key, location) for key, location in nodes.items()],
        segments,
    )


def grid() -> RoadNetwork:
    nodes = {"A": A, "B": B, "C": C, "D": D, "E": E, "F": F}
    return network(
        nodes,
        [
            segment("ab", "A", "B", (A, B)),
            segment("bc", "B", "C", (B, C)),
            segment("de", "D", "E", (D, E)),
            segment("ef", "E", "F", (E, F)),
            segment("ad", "A", "D", (A, D), road_class=RoadClass.PRIMARY, speed_limit_kph=60.0),
            segment("be", "B", "E", (B, E), road_class=RoadClass.PRIMARY, speed_limit_kph=60.0),
            segment("cf", "C", "F", (C, F), road_class=RoadClass.PRIMARY, speed_limit_kph=60.0),
        ],
    )


def square() -> RoadNetwork:
    return network(
        {"A": A, "B": B, "D": D, "E": E},
        [
            segment("ab", "A", "B", (A, B)),
            segment("be", "B", "E", (B, E)),
            segment("ed", "E", "D", (E, D)),
            segment("da", "D", "A", (D, A)),
        ],
    )


def line(*, oneway: bool = False) -> RoadNetwork:
    return network(
        {"A": A, "B": B, "C": C},
        [
            segment(
                "ab",
                "A",
                "B",
                (A, B),
                forward=BOTH,
                backward=frozenset() if oneway else BOTH,
            ),
            segment("bc", "B", "C", (B, C)),
        ],
    )


def disconnected() -> RoadNetwork:
    return network(
        {"A": A, "B": B, "G": G},
        [
            segment("ab", "A", "B", (A, B)),
            segment("g", "G", "G", (G, LatLon(G.lat, G.lon + 0.001))),
        ],
    )


@pytest.fixture
def grid_network() -> RoadNetwork:
    return grid()


@pytest.fixture
def square_network() -> RoadNetwork:
    return square()


@pytest.fixture
def engine(grid_network: RoadNetwork) -> LocalRoutingEngine:
    return LocalRoutingEngine.from_network(grid_network)


def node_index(network_: RoadNetwork, key: str) -> int:
    return next(index for index, node in enumerate(network_.nodes) if node.key == key)


def midpoint(first: LatLon, second: LatLon, fraction: float = 0.5) -> LatLon:
    return LatLon(
        first.lat + (second.lat - first.lat) * fraction,
        first.lon + (second.lon - first.lon) * fraction,
    )


def close(first: timedelta, second: timedelta, *, relative: float = 1e-6) -> bool:
    return abs(first.total_seconds() - second.total_seconds()) <= relative * max(1.0, abs(second.total_seconds()))
