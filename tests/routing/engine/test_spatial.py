import math

import pytest

from parkly.routing.engine import (
    GeometryStore,
    GraphResolver,
    RTreeSpatialIndex,
    build_graph,
)
from parkly.routing.engine.geo import haversine_m
from parkly.routing.exceptions import SnapFailed
from parkly.routing.types import LatLon, TravelMode

from .conftest import OCEAN, WALKING, A, B, line, midpoint, network, segment, square


class TestGeometryStore:
    def test_projects_point_to_middle_of_edge(self) -> None:
        store = GeometryStore([(A, B)])
        point = midpoint(A, B)

        projection = store.project(0, point)

        assert projection.fraction == pytest.approx(0.5, abs=1e-6)
        assert projection.distance_m == pytest.approx(0.0, abs=0.5)
        assert haversine_m(projection.location, point) < 1.0

    def test_projects_point_beyond_segment_end_to_endpoint(self) -> None:
        store = GeometryStore([(A, B)])
        beyond = LatLon(B.lat, B.lon + 0.002)

        projection = store.project(0, beyond)

        assert projection.fraction == pytest.approx(1.0)
        assert projection.position_m == pytest.approx(store.length_m(0))

    def test_position_along_multi_vertex_geometry_uses_cumulative_length(self) -> None:
        corner = LatLon(A.lat, A.lon + 0.001)
        end = LatLon(A.lat + 0.001, A.lon + 0.001)
        store = GeometryStore([(A, corner, end)])

        projection = store.project(0, end)

        assert projection.position_m == pytest.approx(store.length_m(0), rel=1e-6)
        assert projection.position_m > haversine_m(A, corner)

    def test_slice_returns_subgeometry_in_both_directions(self) -> None:
        store = GeometryStore([(A, B)])
        length = store.length_m(0)

        forward = store.slice(0, length * 0.25, length * 0.75)
        backward = store.slice(0, length * 0.75, length * 0.25)

        assert haversine_m(forward[0], forward[-1]) == pytest.approx(length * 0.5, rel=0.01)
        assert forward == tuple(reversed(backward))

    def test_slice_at_endpoint_is_single_point(self) -> None:
        store = GeometryStore([(A, B)])

        assert len(store.slice(0, 10.0, 10.0)) == 1


class TestSpatialIndex:
    def test_finds_segments_near_point(self) -> None:
        graph = build_graph(square())
        index = RTreeSpatialIndex(graph.geometry)

        candidates = index.candidates(midpoint(A, B), radius_m=50.0)

        assert 0 in candidates

    def test_returns_nothing_far_from_network(self) -> None:
        graph = build_graph(square())
        index = RTreeSpatialIndex(graph.geometry)

        assert index.candidates(OCEAN, radius_m=100.0) == ()

    def test_search_bounds_returns_contained_segments(self) -> None:
        graph = build_graph(square())
        index = RTreeSpatialIndex(graph.geometry)

        result = index.search_bounds(A.lat - 0.0001, A.lon - 0.0001, A.lat + 0.0001, A.lon + 0.0002)

        assert set(result) == {0, 3}


class TestResolver:
    def test_snaps_to_nearest_segment(self) -> None:
        graph = build_graph(square())
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry), max_snap_distance_m=100.0)
        point = LatLon(A.lat + 0.00001, A.lon + 0.0005)

        snap = resolver.resolve(point, TravelMode.DRIVING)

        assert snap.segment_index == 0
        assert 0.0 < snap.fraction < 1.0
        assert haversine_m(snap.location, point) < 5.0

    def test_bidirectional_segment_offers_both_directions(self) -> None:
        graph = build_graph(square())
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry))

        snap = resolver.resolve(midpoint(A, B), TravelMode.DRIVING)

        assert snap.forward_edge_id is not None
        assert snap.backward_edge_id is not None

    def test_one_way_segment_offers_forward_direction_only(self) -> None:
        graph = build_graph(line(oneway=True))
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry))

        snap = resolver.resolve(midpoint(A, B), TravelMode.DRIVING)

        assert snap.forward_edge_id is not None
        assert snap.backward_edge_id is None

    def test_walking_only_segment_is_not_snapped_for_driving(self) -> None:
        walking_only = network(
            {"A": A, "B": B},
            [segment("ab", "A", "B", (A, B), forward=WALKING, backward=WALKING)],
        )
        graph = build_graph(walking_only)
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry))

        with pytest.raises(SnapFailed):
            resolver.resolve(midpoint(A, B), TravelMode.DRIVING)

    def test_point_outside_network_raises_snap_failure(self) -> None:
        graph = build_graph(square())
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry), max_snap_distance_m=100.0)

        with pytest.raises(SnapFailed):
            resolver.resolve(OCEAN, TravelMode.WALKING)

    def test_position_is_measured_from_segment_source(self) -> None:
        graph = build_graph(square())
        resolver = GraphResolver(graph, RTreeSpatialIndex(graph.geometry))
        point = midpoint(A, B, 0.25)

        snap = resolver.resolve(point, TravelMode.WALKING)

        assert snap.position_m == pytest.approx(snap.length_m * 0.25, abs=1.0)
        assert snap.fraction == pytest.approx(0.25, abs=0.01)
        assert math.isclose(snap.snap_distance_m, 0.0, abs_tol=2.0)
