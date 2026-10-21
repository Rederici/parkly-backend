import math
from dataclasses import FrozenInstanceError

import pytest

from parkly.routing.types.geometry import Area, LatLon, Polygon, Ring

A = LatLon(55.00, 37.00)
B = LatLon(55.00, 37.10)
C = LatLon(55.10, 37.10)
D = LatLon(55.10, 37.00)

HOLE = Ring(
    (
        LatLon(55.02, 37.02),
        LatLon(55.02, 37.04),
        LatLon(55.04, 37.04),
    ),
)


class TestLatLon:
    @pytest.mark.parametrize(
        ("lat", "lon"),
        [(0, 0), (90, 180), (-90, -180), (55.75, 37.61)],
        ids=["origin", "max-bounds", "min-bounds", "moscow"],
    )
    def test_accepts_valid_coordinates(self, lat: float, lon: float) -> None:
        point = LatLon(lat, lon)

        assert (point.lat, point.lon) == (lat, lon)

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (90.001, 0),
            (-90.001, 0),
            (0, 180.001),
            (0, -180.001),
            (math.nan, 0),
            (0, math.nan),
            (math.inf, 0),
            (0, -math.inf),
        ],
        ids=[
            "lat-too-high",
            "lat-too-low",
            "lon-too-high",
            "lon-too-low",
            "lat-nan",
            "lon-nan",
            "lat-inf",
            "lon-neg-inf",
        ],
    )
    def test_rejects_invalid_coordinates(self, lat: float, lon: float) -> None:
        with pytest.raises(ValueError):
            LatLon(lat, lon)

    def test_equal_points_are_interchangeable_dict_keys(self) -> None:
        assert LatLon(1.0, 2.0) == LatLon(1.0, 2.0)
        assert hash(LatLon(1.0, 2.0)) == hash(LatLon(1.0, 2.0))
        assert {LatLon(1.0, 2.0): "value"}[LatLon(1.0, 2.0)] == "value"

    def test_lat_and_lon_are_not_interchangeable(self) -> None:
        assert LatLon(10.0, 20.0) != LatLon(20.0, 10.0)

    def test_is_immutable(self) -> None:
        point = LatLon(1.0, 2.0)

        with pytest.raises(FrozenInstanceError):
            point.lat = 3.0  # type: ignore


class TestRing:
    def test_accepts_three_or_more_distinct_vertices(self) -> None:
        assert Ring((A, B, C)).geometry == (A, B, C)
        assert Ring((A, B, C, D)).geometry == (A, B, C, D)

    @pytest.mark.parametrize(
        "vertices",
        [(), (A,), (A, B)],
        ids=["empty", "one-vertex", "two-vertices"],
    )
    def test_rejects_fewer_than_three_vertices(self, vertices: tuple[LatLon, ...]) -> None:
        with pytest.raises(ValueError):
            Ring(vertices)

    def test_rejects_explicitly_closed_ring(self) -> None:
        with pytest.raises(ValueError):
            Ring((A, B, C, A))

    def test_rejects_degenerate_ring_that_returns_to_start(self) -> None:
        with pytest.raises(ValueError):
            Ring((A, B, A))

    def test_vertex_order_matters_for_equality(self) -> None:
        assert Ring((A, B, C)) == Ring((A, B, C))
        assert Ring((A, B, C)) != Ring((C, B, A))

    def test_is_hashable_and_immutable(self) -> None:
        ring = Ring((A, B, C))

        assert hash(ring) == hash(Ring((A, B, C)))
        with pytest.raises(FrozenInstanceError):
            ring.geometry = (A, B, D)  # pyright: ignore[reportAttributeAccessIssue]


class TestPolygon:
    def test_without_holes_is_plain_polygon(self) -> None:
        polygon = Polygon(exterior=Ring((A, B, C, D)), holes=())

        assert polygon.holes == ()

    def test_holes_are_separate_rings_next_to_exterior(self) -> None:
        exterior = Ring((A, B, C, D))

        polygon = Polygon(exterior=exterior, holes=(HOLE,))

        assert polygon.exterior == exterior
        assert polygon.holes == (HOLE,)

    def test_equality_and_hash_are_structural(self) -> None:
        first = Polygon(Ring((A, B, C, D)), (HOLE,))
        second = Polygon(Ring((A, B, C, D)), (HOLE,))

        assert first == second
        assert hash(first) == hash(second)
        assert first != Polygon(Ring((A, B, C, D)), ())


class TestArea:
    def test_rejects_empty_area(self) -> None:
        with pytest.raises(ValueError):
            Area(())

    def test_keeps_polygons_in_given_order(self) -> None:
        first = Polygon(Ring((A, B, C)), ())
        second = Polygon(Ring((A, C, D)), ())

        assert Area((first, second)).polygons == (first, second)
        assert Area((second, first)).polygons == (second, first)

    def test_is_hashable(self) -> None:
        polygon = Polygon(Ring((A, B, C)), ())

        assert hash(Area((polygon,))) == hash(Area((polygon,)))
