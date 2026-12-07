import pytest

from parkly.routing.engine.geometry import GeometryStore
from parkly.routing.engine.spatial import RTreeSpatialIndex
from parkly.routing.types import LatLon


def test_search_points_and_rectangles() -> None:
    tree = RTreeSpatialIndex()
    tree.insert_point(10, LatLon(55.0, 37.0))
    tree.insert_point(20, LatLon(55.1, 37.1))
    tree.insert_bounds(30, 55.0, 36.99, 55.02, 37.01)

    assert set(tree.search_bounds(54.99, 36.995, 55.01, 37.005)) == {10, 30}


def test_nearest_filters_rectangle_corners_and_limits_k() -> None:
    tree = RTreeSpatialIndex()
    point = LatLon(0, 0)
    tree.insert_point(1, LatLon(0.0003, 0))
    tree.insert_point(2, LatLon(0.0005, 0))
    tree.insert_point(3, LatLon(0.0008, 0.0008))

    assert set(tree.candidates(point, radius_m=100)) == {1, 2, 3}
    assert tuple(tree.nearest(point, k=3, radius_m=100)) == (1, 2)
    assert tuple(tree.nearest(point, k=1, radius_m=100)) == (1,)


def test_nearest_uses_meters_not_degrees() -> None:
    tree = RTreeSpatialIndex()
    tree.insert_point(1, LatLon(60.001, 30))
    tree.insert_point(2, LatLon(60, 30.0015))

    assert tuple(tree.nearest(LatLon(60, 30))) == (2,)
    assert tuple(tree.nearest(LatLon(60, 30), k=5)) == (2, 1)


def test_nearest_segment_uses_geometry_not_only_bounds() -> None:
    geometry = GeometryStore(
        (
            (LatLon(0, 0.002), LatLon(0.002, 0)),
            (LatLon(0.0003, -0.001), LatLon(0.0003, 0.001)),
        )
    )
    tree = RTreeSpatialIndex(geometry)
    point = LatLon(0, 0)

    assert set(tree.candidates(point, radius_m=100)) == {0, 1}
    assert tuple(tree.nearest(point, k=2, radius_m=100)) == (1,)
    assert tuple(tree.nearest(point)) == (1,)


def test_nearest_rectangle_uses_distance_to_rectangle() -> None:
    tree = RTreeSpatialIndex()
    tree.insert_bounds(1, 0.001, -0.001, 0.002, 0.001)
    tree.insert_bounds(2, -0.001, -0.001, 0.001, 0.001)

    assert tuple(tree.nearest(LatLon(0, 0), k=2)) == (2, 1)


def test_clear_and_rebuild() -> None:
    tree = RTreeSpatialIndex()
    point = LatLon(0, 0)
    assert tuple(tree.nearest(point)) == ()
    tree.insert_point(1, point)
    tree.clear()
    assert tuple(tree.candidates(point, radius_m=100)) == ()
    tree.rebuild(entries=((2, (0, 0, 0, 0)),))
    assert tuple(tree.nearest(point, radius_m=0)) == (2,)
    tree.rebuild(GeometryStore(((LatLon(0, 0), LatLon(0, 0.001)),)))
    assert tuple(tree.nearest(point)) == (0,)


def test_duplicate_id_and_invalid_search_parameters() -> None:
    tree = RTreeSpatialIndex()
    point = LatLon(0, 0)
    tree.insert_point(1, point)
    with pytest.raises(ValueError):
        tree.insert_point(1, point)
    with pytest.raises(ValueError):
        tree.nearest(point, k=0)
    with pytest.raises(ValueError):
        tree.nearest(point, radius_m=-1)
    with pytest.raises(ValueError):
        tree.candidates(point, radius_m=-1)
