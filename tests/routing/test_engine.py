import math
from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from datetime import timedelta

import httpx
import pytest

from parkly.routing.exceptions import EngineUnavailable, NoRouteFound, RoutingError
from parkly.routing.ports import RoutingEngine
from parkly.routing.types.engine import (
    Isochrone,
    Matrix,
    Route,
    TravelCost,
    TravelMode,
)
from parkly.routing.types.geometry import Area, LatLon, Polygon, Ring
from parkly.routing.valhalla.client import ValhallaHttpClient

# Все точки лежат внутри экстракта 37.55–37.70, 55.70–55.80
RED_SQUARE = LatLon(55.7539, 37.6208)
TRETYAKOV = LatLon(55.7414, 37.6209)
GORKY_PARK = LatLon(55.7312, 37.6020)
PUSHKIN_SQUARE = LatLon(55.7656, 37.6044)

# Посреди Атлантики дорожной сети рядом нет
OPEN_OCEAN = LatLon(0.0, 0.0)

# Точка приземляется на ближайшую дорогу, поэтому допускаем небольшой сдвиг
SNAP_TOLERANCE_M = 200.0


def haversine_m(a: LatLon, b: LatLon) -> float:
    radius = 6_371_000.0
    phi1, phi2 = math.radians(a.lat), math.radians(b.lat)
    dphi = phi2 - phi1
    dlmb = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


def ring_contains(ring: Ring, point: LatLon) -> bool:
    inside = False
    vertices = ring.geometry
    for i, current in enumerate(vertices):
        previous = vertices[i - 1]
        crosses = (current.lat > point.lat) != (previous.lat > point.lat)
        if crosses:
            t = (point.lat - current.lat) / (previous.lat - current.lat)
            if point.lon < current.lon + t * (previous.lon - current.lon):
                inside = not inside
    return inside


def bbox(isochrone: Isochrone) -> tuple[float, float, float, float]:
    points = [p for polygon in isochrone.area.polygons for p in polygon.exterior.geometry]
    return (
        min(p.lat for p in points),
        min(p.lon for p in points),
        max(p.lat for p in points),
        max(p.lon for p in points),
    )


A = LatLon(55.00, 37.00)
B = LatLon(55.00, 37.10)
C = LatLon(55.10, 37.10)
D = LatLon(55.10, 37.00)


def cost(seconds: float, meters: float | None = None) -> TravelCost:
    return TravelCost(
        duration=timedelta(seconds=seconds),
        distance_m=seconds * 10 if meters is None else meters,
    )


def matrix(
    sources: Sequence[LatLon],
    targets: Sequence[LatLon],
    table: Sequence[Sequence[TravelCost | None]],
) -> Matrix:
    return Matrix.from_table(sources, targets, table)


class TestTravelMode:
    def test_values_are_stable_strings(self) -> None:
        assert TravelMode.DRIVING == "driving"
        assert TravelMode.WALKING == "walking"

    def test_is_constructible_from_value(self) -> None:
        assert TravelMode("walking") is TravelMode.WALKING

    def test_rejects_unknown_value(self) -> None:
        with pytest.raises(ValueError):
            TravelMode("flying")


class TestTravelCost:
    def test_equality_is_structural(self) -> None:
        assert cost(60, 500.0) == cost(60, 500.0)
        assert cost(60, 500.0) != cost(61, 500.0)
        assert cost(60, 500.0) != cost(60, 501.0)

    def test_zero_cost_is_valid(self) -> None:
        assert TravelCost(timedelta(0), 0.0).duration == timedelta(0)


class TestMatrixLookup:
    def test_one_to_many(self) -> None:
        user, p1, p2 = A, B, C
        m = matrix([user], [p1, p2], [[cost(60), None]])

        assert m.cost(user, p1) == cost(60)
        assert m.cost(user, p2) is None

    def test_many_to_one(self) -> None:
        p1, p2, dest = A, B, C
        m = matrix([p1, p2], [dest], [[cost(30)], [cost(45)]])

        assert m.costs_to(dest) == {p1: cost(30), p2: cost(45)}

    def test_table_cells_are_not_transposed(self) -> None:
        ac, ad, bc, bd = cost(1), cost(2), cost(3), cost(4)
        m = matrix([A, B], [C, D], [[ac, ad], [bc, bd]])

        assert m.cost(A, C) == ac
        assert m.cost(A, D) == ad
        assert m.cost(B, C) == bc
        assert m.cost(B, D) == bd

    def test_costs_from_returns_every_target_in_input_order(self) -> None:
        m = matrix([A], [D, B, C], [[cost(1), None, cost(3)]])

        result = m.costs_from(A)

        assert list(result) == [D, B, C]
        assert list(result.values()) == [cost(1), None, cost(3)]

    def test_costs_to_returns_every_source_in_input_order(self) -> None:
        m = matrix([D, B, C], [A], [[cost(1)], [None], [cost(3)]])

        result = m.costs_to(A)

        assert list(result) == [D, B, C]
        assert list(result.values()) == [cost(1), None, cost(3)]

    def test_costs_from_returns_independent_mapping_each_call(self) -> None:
        m = matrix([A], [B, C], [[cost(1), cost(2)]])

        first, second = m.costs_from(A), m.costs_from(A)

        assert first == second
        assert first is not second

    def test_direction_matters_in_square_matrix(self) -> None:
        zero = TravelCost(timedelta(0), 0.0)
        m = matrix([A, B], [A, B], [[zero, cost(10)], [cost(20), zero]])

        assert m.cost(A, A) == zero
        assert m.cost(A, B) == cost(10)
        assert m.cost(B, A) == cost(20)


class TestMatrixUnknownPoints:
    def test_unreachable_pair_is_none_not_an_error(self) -> None:
        m = matrix([A], [B], [[None]])

        assert m.cost(A, B) is None

    def test_unknown_source_raises(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(C, B)
        with pytest.raises(KeyError):
            m.costs_from(C)

    def test_unknown_target_raises(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(A, C)
        with pytest.raises(KeyError):
            m.costs_to(C)

    def test_roles_are_not_interchangeable(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(B, A)
        with pytest.raises(KeyError):
            m.costs_from(B)
        with pytest.raises(KeyError):
            m.costs_to(A)


class TestMatrixConstruction:
    @pytest.mark.parametrize(
        "table",
        [
            [],
            [[cost(1)]],
            [[cost(1), cost(2), cost(3)]],
            [[cost(1), cost(2)], [cost(1), cost(2)]],
        ],
        ids=["no-rows", "short-row", "long-row", "extra-row"],
    )
    def test_rejects_table_that_does_not_match_points(self, table: list[list[TravelCost | None]]) -> None:
        with pytest.raises(ValueError):
            matrix([A], [B, C], table)

    def test_accepts_any_sequences_and_stores_tuples(self) -> None:
        m = matrix([A, B], (C,), ([cost(1)], (cost(2),)))

        assert m.sources == (A, B)
        assert m.targets == (C,)

    def test_duplicate_points_collapse_in_lookups_but_not_in_inputs(self) -> None:
        m = matrix(
            [A],
            [B, B],
            [[cost(5), cost(5)]],
        )

        assert m.targets == (B, B)
        assert m.costs_from(A) == {B: cost(5)}
        assert m.cost(A, B) == cost(5)

    def test_costs_mapping_is_read_only(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(TypeError):
            m.costs[(A, B)] = None  # type: ignore

    def test_is_immutable(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(FrozenInstanceError):
            m.sources = (C,)  # type: ignore


class TestContract:
    def test_client_satisfies_routing_engine_port(self, engine: ValhallaHttpClient) -> None:
        assert isinstance(engine, RoutingEngine)


class TestStatus:
    async def test_reports_version(self, engine: RoutingEngine) -> None:
        status = await engine.status()

        assert status.version
        assert status.raw


class TestRoute:
    def test_start_and_end_are_first_and_last_geometry_vertices(self) -> None:
        route = Route(timedelta(minutes=3), 1200.0, (A, B, C))

        assert route.start == A
        assert route.end == C

    def test_two_vertices_are_enough(self) -> None:
        route = Route(timedelta(seconds=30), 100.0, (A, B))

        assert (route.start, route.end) == (A, B)

    @pytest.mark.parametrize(
        "geometry",
        [(), (A,)],
        ids=["empty", "single-vertex"],
    )
    def test_rejects_geometry_shorter_than_two_vertices(self, geometry: tuple[LatLon, ...]) -> None:
        with pytest.raises(ValueError):
            Route(timedelta(seconds=1), 1.0, geometry)

    def test_is_immutable_and_hashable(self) -> None:
        route = Route(timedelta(seconds=1), 1.0, (A, B))

        assert hash(route) == hash(Route(timedelta(seconds=1), 1.0, (A, B)))
        with pytest.raises(FrozenInstanceError):
            route.distance_m = 5.0  # type: ignore

    @pytest.mark.parametrize("mode", list(TravelMode))
    async def test_returns_plausible_route(self, engine: RoutingEngine, mode: TravelMode) -> None:
        route = await engine.route(RED_SQUARE, GORKY_PARK, mode)

        assert route.duration > timedelta(0)
        assert route.distance_m > 0
        assert len(route.geometry) >= 2
        assert route.distance_m >= haversine_m(RED_SQUARE, GORKY_PARK) * 0.99

    async def test_distance_is_in_metres_not_kilometres(self, engine: RoutingEngine) -> None:
        route = await engine.route(RED_SQUARE, GORKY_PARK, TravelMode.DRIVING)

        assert 1_000 < route.distance_m < 15_000

    async def test_geometry_starts_and_ends_near_requested_points(self, engine: RoutingEngine) -> None:
        route = await engine.route(RED_SQUARE, GORKY_PARK, TravelMode.WALKING)

        assert haversine_m(route.start, RED_SQUARE) < SNAP_TOLERANCE_M
        assert haversine_m(route.end, GORKY_PARK) < SNAP_TOLERANCE_M

    async def test_walking_is_slower_than_driving_over_long_distance(self, engine: RoutingEngine) -> None:
        driving = await engine.route(RED_SQUARE, GORKY_PARK, TravelMode.DRIVING)
        walking = await engine.route(RED_SQUARE, GORKY_PARK, TravelMode.WALKING)

        assert walking.duration > driving.duration

    async def test_polyline_decoding_matches_reported_length(self, engine: RoutingEngine) -> None:
        route = await engine.route(RED_SQUARE, PUSHKIN_SQUARE, TravelMode.DRIVING)

        polyline_length = sum(
            haversine_m(a, b)
            for a, b in zip(
                route.geometry,
                route.geometry[1:],
                strict=False,
            )
        )

        assert polyline_length == pytest.approx(route.distance_m, rel=0.05)

    async def test_no_road_near_point_is_routing_error_not_outage(self, engine: RoutingEngine) -> None:
        with pytest.raises(RoutingError) as info:
            await engine.route(RED_SQUARE, OPEN_OCEAN, TravelMode.DRIVING)

        assert not isinstance(info.value, (NoRouteFound, EngineUnavailable))


class TestMatrix:
    SOURCES = (RED_SQUARE, TRETYAKOV)
    TARGETS = (GORKY_PARK, PUSHKIN_SQUARE, TRETYAKOV)

    async def test_every_pair_is_reachable_in_city_center(self, engine: RoutingEngine) -> None:
        matrix = await engine.matrix(self.SOURCES, self.TARGETS, TravelMode.DRIVING)

        for source in self.SOURCES:
            for target in self.TARGETS:
                cost = matrix.cost(source, target)
                assert cost is not None
                assert cost.duration >= timedelta(0)
                assert cost.distance_m >= 0

    async def test_preserves_requested_points(self, engine: RoutingEngine) -> None:
        matrix = await engine.matrix(self.SOURCES, self.TARGETS, TravelMode.DRIVING)

        assert matrix.sources == tuple(self.SOURCES)
        assert matrix.targets == tuple(self.TARGETS)

    async def test_point_to_itself_costs_almost_nothing(self, engine: RoutingEngine) -> None:
        matrix = await engine.matrix(self.SOURCES, self.TARGETS, TravelMode.WALKING)

        cost = matrix.cost(TRETYAKOV, TRETYAKOV)

        assert cost is not None
        assert cost.duration < timedelta(minutes=1)

    @pytest.mark.parametrize("mode", list(TravelMode))
    async def test_agrees_with_route_in_both_directions(self, engine: RoutingEngine, mode: TravelMode) -> None:
        matrix = await engine.matrix([RED_SQUARE], [GORKY_PARK], mode)
        reverse = await engine.matrix([GORKY_PARK], [RED_SQUARE], mode)
        forward_route = await engine.route(RED_SQUARE, GORKY_PARK, mode)
        reverse_route = await engine.route(GORKY_PARK, RED_SQUARE, mode)

        forward = matrix.cost(RED_SQUARE, GORKY_PARK)
        backward = reverse.cost(GORKY_PARK, RED_SQUARE)

        assert forward is not None and backward is not None
        assert forward.duration.total_seconds() == pytest.approx(forward_route.duration.total_seconds(), rel=0.05)
        assert forward.distance_m == pytest.approx(forward_route.distance_m, rel=0.05)
        assert backward.duration.total_seconds() == pytest.approx(reverse_route.duration.total_seconds(), rel=0.05)

    async def test_one_to_many_covers_all_targets(self, engine: RoutingEngine) -> None:
        matrix = await engine.matrix([RED_SQUARE], self.TARGETS, TravelMode.WALKING)

        assert set(matrix.costs_from(RED_SQUARE)) == set(self.TARGETS)

    async def test_many_to_one_covers_all_sources(self, engine: RoutingEngine) -> None:
        matrix = await engine.matrix(self.TARGETS, [RED_SQUARE], TravelMode.WALKING)

        assert set(matrix.costs_to(RED_SQUARE)) == set(self.TARGETS)

    async def test_rejects_empty_sources_before_calling_engine(self, engine: RoutingEngine) -> None:
        with pytest.raises(ValueError):
            await engine.matrix([], self.TARGETS, TravelMode.DRIVING)

    async def test_rejects_empty_targets_before_calling_engine(self, engine: RoutingEngine) -> None:
        with pytest.raises(ValueError):
            await engine.matrix(self.SOURCES, [], TravelMode.DRIVING)


class TestIsochrone:
    DURATIONS = (timedelta(minutes=5), timedelta(minutes=10))

    def test_holds_duration_and_area(self) -> None:
        area = Area((Polygon(Ring((A, B, C)), ()),))

        isochrone = Isochrone(timedelta(minutes=10), area)

        assert isochrone.duration == timedelta(minutes=10)
        assert isochrone.area is area

    async def test_returns_one_isochrone_per_duration_ascending(self, engine: RoutingEngine) -> None:
        result = await engine.isochrone(RED_SQUARE, self.DURATIONS, TravelMode.WALKING)

        assert [iso.duration for iso in result] == list(self.DURATIONS)

    async def test_output_is_ascending_even_for_unsorted_input(self, engine: RoutingEngine) -> None:
        result = await engine.isochrone(RED_SQUARE, list(reversed(self.DURATIONS)), TravelMode.WALKING)

        assert [iso.duration for iso in result] == list(self.DURATIONS)

    async def test_durations_are_minutes_not_seconds(self, engine: RoutingEngine) -> None:
        (result,) = await engine.isochrone(RED_SQUARE, [timedelta(minutes=7)], TravelMode.WALKING)

        assert result.duration == timedelta(minutes=7)

    async def test_zone_contains_its_origin(self, engine: RoutingEngine) -> None:
        (result,) = await engine.isochrone(RED_SQUARE, [timedelta(minutes=10)], TravelMode.WALKING)

        assert any(ring_contains(polygon.exterior, RED_SQUARE) for polygon in result.area.polygons)

    async def test_larger_zone_encloses_smaller_one(self, engine: RoutingEngine) -> None:
        small, large = await engine.isochrone(RED_SQUARE, self.DURATIONS, TravelMode.WALKING)

        s_min_lat, s_min_lon, s_max_lat, s_max_lon = bbox(small)
        l_min_lat, l_min_lon, l_max_lat, l_max_lon = bbox(large)
        assert l_min_lat <= s_min_lat and l_min_lon <= s_min_lon
        assert l_max_lat >= s_max_lat and l_max_lon >= s_max_lon

    async def test_driving_zone_is_larger_than_walking_zone(self, engine: RoutingEngine) -> None:
        (walking,) = await engine.isochrone(RED_SQUARE, [timedelta(minutes=10)], TravelMode.WALKING)
        (driving,) = await engine.isochrone(RED_SQUARE, [timedelta(minutes=10)], TravelMode.DRIVING)

        w = bbox(walking)
        d = bbox(driving)
        assert (d[2] - d[0]) * (d[3] - d[1]) > (w[2] - w[0]) * (w[3] - w[1])

    async def test_rejects_empty_durations(self, engine: RoutingEngine) -> None:
        with pytest.raises(ValueError):
            await engine.isochrone(RED_SQUARE, [], TravelMode.WALKING)


class TestFailures:
    async def test_unreachable_engine_is_engine_unavailable(self) -> None:
        async with ValhallaHttpClient("http://127.0.0.1:1", timeout=2.0) as client:
            with pytest.raises(EngineUnavailable):
                await client.status()

    async def test_injected_http_client_is_not_closed_by_adapter(self, valhalla_url: str) -> None:
        async with httpx.AsyncClient(base_url=valhalla_url, trust_env=False) as http:
            adapter = ValhallaHttpClient(valhalla_url, client=http)

            await adapter.aclose()

            assert not http.is_closed
            assert (await adapter.status()).version
