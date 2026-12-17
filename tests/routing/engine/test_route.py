from datetime import timedelta

import pytest

from parkly.routing.engine import LocalRoutingEngine, RoutingConfig, SearchAlgorithm
from parkly.routing.engine.geo import haversine_m, polyline_length_m
from parkly.routing.exceptions import InvalidLocation, NoRouteFound, SnapFailed
from parkly.routing.types import LatLon, TravelMode

from .conftest import (
    OCEAN,
    A,
    B,
    D,
    E,
    disconnected,
    line,
    midpoint,
    square,
)


class TestRoute:
    async def test_builds_route_between_coordinates(self, engine: LocalRoutingEngine) -> None:
        route = await engine.route(A, E, TravelMode.DRIVING)

        assert route.duration > timedelta(0)
        assert route.distance_m > 0.0
        assert len(route.geometry) >= 2
        assert route.start == A
        assert route.end == E

    async def test_geometry_length_matches_reported_distance(self, engine: LocalRoutingEngine) -> None:
        route = await engine.route(A, E, TravelMode.DRIVING)

        assert polyline_length_m(route.geometry) == pytest.approx(route.distance_m, rel=0.01)

    async def test_walking_is_slower_than_driving(self, engine: LocalRoutingEngine) -> None:
        driving = await engine.route(A, E, TravelMode.DRIVING)
        walking = await engine.route(A, E, TravelMode.WALKING)

        assert walking.duration > driving.duration

    async def test_same_point_returns_zero_route(self, engine: LocalRoutingEngine) -> None:
        route = await engine.route(A, A, TravelMode.WALKING)

        assert route.duration == timedelta(0)
        assert route.distance_m == 0.0
        assert route.start == route.end


class TestMidEdge:
    async def test_starts_and_ends_inside_segments(self) -> None:
        engine = LocalRoutingEngine.from_network(square())
        origin = midpoint(A, B)
        destination = midpoint(D, E)

        route = await engine.route(origin, destination, TravelMode.DRIVING)

        assert haversine_m(route.start, origin) < 1.0
        assert haversine_m(route.end, destination) < 1.0
        assert 0.0 < route.distance_m < polyline_length_m((A, B, E, D)) * 1.1

    async def test_same_bidirectional_segment_forward(self) -> None:
        engine = LocalRoutingEngine.from_network(square())
        origin = midpoint(A, B, 0.2)
        destination = midpoint(A, B, 0.8)
        expected_distance = haversine_m(A, B) * 0.6

        route = await engine.route(origin, destination, TravelMode.DRIVING)

        assert route.distance_m == pytest.approx(expected_distance, rel=1e-3)
        assert haversine_m(route.start, origin) < 1.0
        assert haversine_m(route.end, destination) < 1.0

    async def test_same_bidirectional_segment_backward(self) -> None:
        engine = LocalRoutingEngine.from_network(square())
        origin = midpoint(A, B, 0.8)
        destination = midpoint(A, B, 0.2)
        expected_distance = haversine_m(A, B) * 0.6

        route = await engine.route(origin, destination, TravelMode.DRIVING)

        assert route.distance_m == pytest.approx(expected_distance, rel=1e-3)

    async def test_same_one_way_segment_forward(self) -> None:
        engine = LocalRoutingEngine.from_network(line(oneway=True))
        origin = midpoint(A, B, 0.2)
        destination = midpoint(A, B, 0.8)

        route = await engine.route(origin, destination, TravelMode.DRIVING)

        assert route.distance_m == pytest.approx(haversine_m(A, B) * 0.6, rel=1e-3)

    async def test_same_one_way_segment_backward_has_no_route(self) -> None:
        engine = LocalRoutingEngine.from_network(line(oneway=True))
        origin = midpoint(A, B, 0.8)
        destination = midpoint(A, B, 0.2)

        with pytest.raises(NoRouteFound):
            await engine.route(origin, destination, TravelMode.DRIVING)


class TestFailures:
    async def test_disconnected_network_has_no_route(self) -> None:
        engine = LocalRoutingEngine.from_network(disconnected())

        with pytest.raises(NoRouteFound):
            await engine.route(A, LatLon(56.0, 38.0), TravelMode.WALKING)

    async def test_point_far_from_network_fails_to_snap(self, engine: LocalRoutingEngine) -> None:
        with pytest.raises(SnapFailed):
            await engine.route(A, OCEAN, TravelMode.DRIVING)

    async def test_non_latlon_arguments_are_rejected(self, engine: LocalRoutingEngine) -> None:
        with pytest.raises(InvalidLocation):
            await engine.route((55.0, 37.0), A, TravelMode.DRIVING)  # type: ignore[arg-type]

    async def test_route_before_loading_graph_is_rejected(self) -> None:
        engine = LocalRoutingEngine()

        with pytest.raises(Exception, match="not loaded"):
            await engine.route(A, B, TravelMode.DRIVING)


class TestDifferentModes:
    async def test_mode_changes_distance_of_route(self) -> None:
        road = square()
        engine = LocalRoutingEngine.from_network(road)
        driving = await engine.route(A, E, TravelMode.DRIVING)
        walking = await engine.route(A, E, TravelMode.WALKING)

        assert driving.distance_m == pytest.approx(walking.distance_m, rel=1e-6)
        assert driving.duration < walking.duration

    async def test_unknown_graph_mode_is_rejected(self, engine: LocalRoutingEngine) -> None:
        with pytest.raises(Exception, match="не поддерживается"):
            await engine.route(A, B, "flying")  # type: ignore[arg-type]

    async def test_route_algorithm_is_configurable(self) -> None:
        network_ = square()
        astar_engine = LocalRoutingEngine.from_network(network_)
        dijkstra_engine = LocalRoutingEngine.from_network(
            network_,
            config=RoutingConfig(route_algorithm=SearchAlgorithm.DIJKSTRA),
        )

        astar_route = await astar_engine.route(A, E, TravelMode.DRIVING)
        dijkstra_route = await dijkstra_engine.route(A, E, TravelMode.DRIVING)

        assert astar_route.duration.total_seconds() == pytest.approx(dijkstra_route.duration.total_seconds())
        assert astar_route.distance_m == pytest.approx(dijkstra_route.distance_m)

    def test_matrix_reject_non_dijkstra_algorithm(self) -> None:
        with pytest.raises(ValueError):
            RoutingConfig(matrix_algorithm=SearchAlgorithm.A_STAR)
