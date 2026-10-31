from datetime import timedelta

import pytest
from pydantic import ValidationError

from parkly.routing.types.engine import Isochrone, Route
from parkly.routing.types.geometry import Area, LatLon, Polygon, Ring
from parkly.routing.valhalla.geojson import (
    IsochroneCollection,
    IsochroneFeature,
    MultiPolygonGeometry,
    PolygonGeometry,
    RouteFeature,
)

A = LatLon(55.0, 37.0)
B = LatLon(55.0, 37.1)
C = LatLon(55.1, 37.1)
D = LatLon(55.1, 37.0)

EXTERIOR = Ring((A, B, C, D))
HOLE = Ring((LatLon(55.02, 37.02), LatLon(55.02, 37.04), LatLon(55.04, 37.04)))
PLAIN = Polygon(EXTERIOR, ())
HOLLOW = Polygon(EXTERIOR, (HOLE,))
OTHER = Polygon(
    Ring((LatLon(56.0, 38.0), LatLon(56.0, 38.1), LatLon(56.1, 38.1))),
    (),
)

PLAIN_RING_GEOJSON = [
    [37.0, 55.0],
    [37.1, 55.0],
    [37.1, 55.1],
    [37.0, 55.1],
    [37.0, 55.0],
]


class TestPolygonGeometry:
    def test_serializes_with_lon_lat_order_and_explicitly_closed_ring(self) -> None:
        data = PolygonGeometry.from_polygon(PLAIN).model_dump(mode="json")

        assert data == {"type": "Polygon", "coordinates": [PLAIN_RING_GEOJSON]}

    def test_holes_follow_exterior_and_are_closed_too(self) -> None:
        data = PolygonGeometry.from_polygon(HOLLOW).model_dump(mode="json")

        exterior, hole = data["coordinates"]
        assert exterior == PLAIN_RING_GEOJSON
        assert hole == [
            [37.02, 55.02],
            [37.04, 55.02],
            [37.04, 55.04],
            [37.02, 55.02],
        ]

    @pytest.mark.parametrize("polygon", [PLAIN, HOLLOW], ids=["plain", "hollow"])
    def test_domain_round_trip(self, polygon: Polygon) -> None:
        geometry = PolygonGeometry.from_polygon(polygon)

        assert geometry.to_polygons() == (polygon,)

    @pytest.mark.parametrize("polygon", [PLAIN, HOLLOW], ids=["plain", "hollow"])
    def test_json_round_trip(self, polygon: Polygon) -> None:
        text = PolygonGeometry.from_polygon(polygon).model_dump_json()

        restored = PolygonGeometry.model_validate_json(text)

        assert restored.to_polygons() == (polygon,)

    def test_parses_foreign_geojson_dropping_closing_vertex_and_swapping_axes(
        self,
    ) -> None:
        geometry = PolygonGeometry.model_validate(
            {
                "type": "Polygon",
                "coordinates": [[[37.0, 55.0], [37.1, 55.0], [37.1, 55.1], [37.0, 55.0]]],
            }
        )

        (polygon,) = geometry.to_polygons()

        assert polygon.exterior.geometry == (
            LatLon(lat=55.0, lon=37.0),
            LatLon(lat=55.0, lon=37.1),
            LatLon(lat=55.1, lon=37.1),
        )
        assert polygon.holes == ()

    def test_ignores_altitude_in_three_dimensional_positions(self) -> None:
        geometry = PolygonGeometry.model_validate(
            {
                "type": "Polygon",
                "coordinates": [
                    [
                        [37.0, 55.0, 150.0],
                        [37.1, 55.0, 151.0],
                        [37.1, 55.1, 152.0],
                        [37.0, 55.0, 150.0],
                    ]
                ],
            }
        )

        (polygon,) = geometry.to_polygons()

        assert polygon.exterior.geometry[0] == LatLon(lat=55.0, lon=37.0)

    @pytest.mark.parametrize(
        "ring",
        [
            [[37.0, 55.0], [37.1, 55.0], [37.1, 55.1], [37.0, 55.1]],
            [[37.0, 55.0], [37.1, 55.0], [37.0, 55.0]],
        ],
        ids=["not-closed", "too-short"],
    )
    def test_rejects_invalid_rings(self, ring: list[list[float]]) -> None:
        with pytest.raises(ValidationError):
            PolygonGeometry.model_validate({"type": "Polygon", "coordinates": [ring]})

    def test_rejects_other_geometry_types(self) -> None:
        with pytest.raises(ValidationError):
            PolygonGeometry.model_validate({"type": "LineString", "coordinates": [[37.0, 55.0], [37.1, 55.1]]})

    def test_closed_in_geojson_but_degenerate_in_domain_is_rejected(self) -> None:
        geometry = PolygonGeometry.model_validate(
            {
                "type": "Polygon",
                "coordinates": [[[37.0, 55.0], [37.1, 55.0], [37.0, 55.0], [37.0, 55.0]]],
            }
        )

        with pytest.raises(ValueError):
            geometry.to_polygons()

    def test_is_immutable(self) -> None:
        geometry = PolygonGeometry.from_polygon(PLAIN)

        with pytest.raises(ValidationError):
            geometry.coordinates = []


class TestMultiPolygonGeometry:
    def test_serializes_one_polygon_entry_per_polygon(self) -> None:
        data = MultiPolygonGeometry.from_polygons([PLAIN, HOLLOW, OTHER]).model_dump(mode="json")

        assert data["type"] == "MultiPolygon"
        assert [len(rings) for rings in data["coordinates"]] == [1, 2, 1]
        assert data["coordinates"][0][0] == PLAIN_RING_GEOJSON

    def test_domain_round_trip_keeps_order(self) -> None:
        polygons = (PLAIN, HOLLOW, OTHER)

        geometry = MultiPolygonGeometry.from_polygons(polygons)

        assert geometry.to_polygons() == polygons

    def test_json_round_trip(self) -> None:
        text = MultiPolygonGeometry.from_polygons([HOLLOW, OTHER]).model_dump_json()

        restored = MultiPolygonGeometry.model_validate_json(text)

        assert restored.to_polygons() == (HOLLOW, OTHER)


class TestRouteFeature:
    ROUTE = Route(
        duration=timedelta(minutes=2, seconds=3.5),
        distance_m=1500.0,
        geometry=(A, B, C),
    )

    def test_serializes_to_geojson_feature(self) -> None:
        data = RouteFeature.from_route(self.ROUTE).model_dump(mode="json")

        assert data == {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": [[37.0, 55.0], [37.1, 55.0], [37.1, 55.1]],
            },
            "properties": {"duration_s": 123.5, "distance_m": 1500.0},
        }

    def test_json_round_trip(self) -> None:
        feature = RouteFeature.from_route(self.ROUTE)

        restored = RouteFeature.model_validate_json(feature.model_dump_json())

        assert restored == feature

    def test_is_immutable(self) -> None:
        feature = RouteFeature.from_route(self.ROUTE)

        with pytest.raises(ValidationError):
            feature.properties = None  # type: ignore


class TestIsochroneFeature:
    def test_single_polygon_becomes_polygon_geometry(self) -> None:
        isochrone = Isochrone(timedelta(minutes=5), Area((HOLLOW,)))

        data = IsochroneFeature.from_isochrone(isochrone).model_dump(mode="json")

        assert data["type"] == "Feature"
        assert data["properties"] == {"duration_s": 300.0}
        assert data["geometry"]["type"] == "Polygon"
        assert len(data["geometry"]["coordinates"]) == 2

    def test_several_polygons_become_multipolygon_geometry(self) -> None:
        isochrone = Isochrone(timedelta(minutes=10), Area((PLAIN, OTHER)))

        data = IsochroneFeature.from_isochrone(isochrone).model_dump(mode="json")

        assert data["properties"] == {"duration_s": 600.0}
        assert data["geometry"]["type"] == "MultiPolygon"
        assert len(data["geometry"]["coordinates"]) == 2

    @pytest.mark.parametrize(
        "area",
        [Area((HOLLOW,)), Area((PLAIN, HOLLOW, OTHER))],
        ids=["single", "multi"],
    )
    def test_area_survives_feature_round_trip(self, area: Area) -> None:
        isochrone = Isochrone(timedelta(minutes=5), area)
        text = IsochroneFeature.from_isochrone(isochrone).model_dump_json()

        geometry = IsochroneFeature.model_validate_json(text).geometry

        assert geometry is not None
        assert geometry.to_polygons() == area.polygons


class TestIsochroneCollection:
    ISOCHRONES = (
        Isochrone(timedelta(minutes=5), Area((PLAIN,))),
        Isochrone(timedelta(minutes=10), Area((HOLLOW, OTHER))),
    )

    def test_keeps_isochrone_order(self) -> None:
        data = IsochroneCollection.from_isochrones(self.ISOCHRONES).model_dump(mode="json")

        assert data["type"] == "FeatureCollection"
        assert [f["properties"]["duration_s"] for f in data["features"]] == [
            300.0,
            600.0,
        ]
        assert "bbox" not in data

    def test_empty_input_gives_empty_collection(self) -> None:
        data = IsochroneCollection.from_isochrones([]).model_dump(mode="json")

        assert data == {"type": "FeatureCollection", "features": []}

    def test_json_round_trip(self) -> None:
        collection = IsochroneCollection.from_isochrones(self.ISOCHRONES)

        restored = IsochroneCollection.model_validate_json(collection.model_dump_json())

        assert restored == collection
