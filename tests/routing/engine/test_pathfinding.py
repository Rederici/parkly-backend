import math

import pytest

from parkly.routing.engine import (
    GraphResolver,
    RoadClass,
    RTreeSpatialIndex,
    VirtualGraphBuilder,
    a_star,
    build_graph,
    dijkstra,
)
from parkly.routing.types import LatLon, TravelMode

from .conftest import A, B, disconnected, line, midpoint, network, node_index, segment, square

ORIGIN = LatLon(55.0, 37.0)
VIA_A = LatLon(55.0, 37.01)
VIA_B = LatLon(55.0, 37.02)
TARGET_POINT = LatLon(55.0, 37.03)


def faster_longer_network():
    return network(
        {"ORIGIN": ORIGIN, "VIA_A": VIA_A, "VIA_B": VIA_B, "TARGET": TARGET_POINT},
        [
            segment("direct", "ORIGIN", "TARGET", (ORIGIN, TARGET_POINT), speed_limit_kph=30.0),
            segment(
                "oa",
                "ORIGIN",
                "VIA_A",
                (ORIGIN, VIA_A),
                road_class=RoadClass.PRIMARY,
                speed_limit_kph=100.0,
            ),
            segment(
                "ab",
                "VIA_A",
                "VIA_B",
                (VIA_A, VIA_B),
                road_class=RoadClass.PRIMARY,
                speed_limit_kph=100.0,
            ),
            segment(
                "bt",
                "VIA_B",
                "TARGET",
                (VIA_B, TARGET_POINT),
                road_class=RoadClass.PRIMARY,
                speed_limit_kph=100.0,
            ),
        ],
    )


class TestDijkstra:
    def test_finds_shortest_path(self) -> None:
        road = square()
        graph = build_graph(road)
        source = node_index(road, "A")
        target = node_index(road, "E")

        result = dijkstra(graph.view(TravelMode.DRIVING), source, targets={target})

        assert result.reached(target)
        assert result.costs[target] > 0.0
        assert result.distances[target] > 0.0

    def test_prefers_longer_distance_but_lower_time(self) -> None:
        road = faster_longer_network()
        graph = build_graph(road)
        source = node_index(road, "ORIGIN")
        target = node_index(road, "TARGET")

        result = dijkstra(graph.view(TravelMode.DRIVING), source, targets={target})
        direct_road = network(
            {"ORIGIN": ORIGIN, "TARGET": TARGET_POINT},
            [segment("direct", "ORIGIN", "TARGET", (ORIGIN, TARGET_POINT), speed_limit_kph=30.0)],
        )
        direct_graph = build_graph(direct_road)
        direct = dijkstra(direct_graph.view(TravelMode.DRIVING), 0, targets={1})

        assert result.costs[target] < direct.costs[1]
        assert result.distances[target] == pytest.approx(3 * graph.geometry.length_m(1), rel=1e-6)
        assert result.distances[target] > direct.distances[1]

    def test_restores_edges_in_travel_order(self) -> None:
        road = square()
        graph = build_graph(road)
        source = node_index(road, "A")
        target = node_index(road, "E")

        result = dijkstra(graph.view(TravelMode.DRIVING), source, targets={target})
        edges = result.path_edges(target)

        assert len(edges) == 2
        current = source
        for edge in edges:
            assert int(graph.edge_sources[edge]) == current
            current = int(graph.targets[edge])
        assert current == target

    def test_reports_unreachable_target(self) -> None:
        road = disconnected()
        graph = build_graph(road)
        source = node_index(road, "A")
        target = node_index(road, "G")

        result = dijkstra(graph.view(TravelMode.WALKING), source, targets={target})

        assert not result.reached(target)

    def test_respects_directed_edges(self) -> None:
        road = line(oneway=True)
        graph = build_graph(road)
        view = graph.view(TravelMode.DRIVING)
        a = node_index(road, "A")
        b = node_index(road, "B")

        forward = dijkstra(view, a, targets={b})
        backward = dijkstra(view, b, targets={a})

        assert forward.reached(b)
        assert not backward.reached(a)

    def test_respects_mode_access(self) -> None:
        walking_only = network(
            {"A": A, "B": B},
            [
                segment(
                    "ab",
                    "A",
                    "B",
                    (A, B),
                    forward=frozenset({TravelMode.WALKING}),
                    backward=frozenset({TravelMode.WALKING}),
                )
            ],
        )
        graph = build_graph(walking_only)

        assert dijkstra(graph.view(TravelMode.WALKING), 0, targets={1}).reached(1)
        assert not dijkstra(graph.view(TravelMode.DRIVING), 0, targets={1}).reached(1)

    def test_does_not_expand_beyond_max_cost(self) -> None:
        graph = build_graph(square())
        view = graph.view(TravelMode.WALKING)

        result = dijkstra(view, 0, max_cost=10.0)
        finite = [float(cost) for cost in result.costs if math.isfinite(float(cost))]

        assert max(finite) <= 10.0


class TestAStar:
    def test_matches_dijkstra_cost(self) -> None:
        road = faster_longer_network()
        graph = build_graph(road)
        view = graph.view(TravelMode.DRIVING)
        source = node_index(road, "ORIGIN")
        target = node_index(road, "TARGET")

        dijkstra_result = dijkstra(view, source, targets={target})
        astar_result = a_star(view, source, target)

        assert astar_result.costs[target] == pytest.approx(dijkstra_result.costs[target], rel=1e-9)
        assert astar_result.path_edges(target) == dijkstra_result.path_edges(target)

    def test_reports_unreachable_target(self) -> None:
        graph = build_graph(line(oneway=True))

        result = a_star(graph.view(TravelMode.DRIVING), 1, 0)

        assert not result.reached(0)
        assert result.path_edges(0) == ()


class TestVirtualNodes:
    def _resolver(self, graph) -> GraphResolver:
        return GraphResolver(graph, RTreeSpatialIndex(graph.geometry))

    def test_mid_edge_start_and_finish_are_reachable(self) -> None:
        graph = build_graph(square())
        view = graph.view(TravelMode.DRIVING)
        resolver = self._resolver(graph)
        origin = resolver.resolve(midpoint(A, B), TravelMode.DRIVING)
        destination = resolver.resolve(midpoint(LatLon(55.001, 37.001), LatLon(55.001, 37.0)), TravelMode.DRIVING)
        builder = VirtualGraphBuilder(view)
        source = builder.add(origin)
        target = builder.add(destination)

        result = dijkstra(builder.build(), source, targets={target})

        assert result.reached(target)
        assert len(result.path_edges(target)) > 0

    def test_two_virtual_nodes_on_same_edge_have_direct_connection(self) -> None:
        graph = build_graph(square())
        view = graph.view(TravelMode.DRIVING)
        resolver = self._resolver(graph)
        first = resolver.resolve(midpoint(A, B, 0.25), TravelMode.DRIVING)
        second = resolver.resolve(midpoint(A, B, 0.75), TravelMode.DRIVING)
        builder = VirtualGraphBuilder(view)
        source = builder.add(first)
        target = builder.add(second)

        result = dijkstra(builder.build(), source, targets={target})

        assert result.reached(target)
        assert result.costs[target] == pytest.approx(float(view.weights[first.forward_edge_id]) * 0.5, rel=1e-3)

    def test_virtual_finish_connected_to_base_graph(self) -> None:
        graph = build_graph(square())
        view = graph.view(TravelMode.DRIVING)
        resolver = self._resolver(graph)
        destination = resolver.resolve(midpoint(A, B, 0.5), TravelMode.DRIVING)
        builder = VirtualGraphBuilder(view)
        source = node_index(square(), "D")
        target = builder.add(destination)

        result = dijkstra(builder.build(), source, targets={target})

        assert result.reached(target)
