"""GeoJSON-представление доменных типов и разбор GeoJSON-геометрий.

Основано на geojson-pydantic. Все соглашения GeoJSON живут только здесь:
порядок координат [lon, lat] (в домене — (lat, lon)) и явное замыкание колец
повтором первой точки (в домене Ring замкнут неявно).

Домен про этот модуль ничего не знает: зависимость идёт только отсюда в домен.
"""

from collections.abc import Sequence
from typing import Self

import geojson_pydantic as gj
from geojson_pydantic.types import Position, Position2D
from pydantic import BaseModel, ConfigDict

from parkly.routing.types import Isochrone, LatLon, Polygon, Ring, Route


def _position(point: LatLon) -> Position:
    return Position2D(longitude=point.lon, latitude=point.lat)


def _ring_coordinates(ring: Ring) -> list[Position]:
    coordinates = [_position(p) for p in ring.geometry]
    coordinates.append(coordinates[0])
    return coordinates


def _ring_from_positions(positions: Sequence[Position]) -> Ring:
    points = tuple(LatLon(lat=p.latitude, lon=p.longitude) for p in positions)
    return Ring(points[:-1])


def _polygon_coordinates(polygon: Polygon) -> list[list[Position]]:
    return [
        _ring_coordinates(polygon.exterior),
        *(_ring_coordinates(hole) for hole in polygon.holes),
    ]


def _polygon_from_coordinates(rings: Sequence[Sequence[Position]]) -> Polygon:
    return Polygon(
        exterior=_ring_from_positions(rings[0]),
        holes=tuple(_ring_from_positions(ring) for ring in rings[1:]),
    )


class PolygonGeometry(gj.Polygon):
    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_polygon(cls, polygon: Polygon) -> Self:
        return cls(type="Polygon", coordinates=_polygon_coordinates(polygon))

    def to_polygons(self) -> tuple[Polygon, ...]:
        return (_polygon_from_coordinates(self.coordinates),)


class MultiPolygonGeometry(gj.MultiPolygon):
    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_polygons(cls, polygons: Sequence[Polygon]) -> Self:
        return cls(
            type="MultiPolygon",
            coordinates=[_polygon_coordinates(polygon) for polygon in polygons],
        )

    def to_polygons(self) -> tuple[Polygon, ...]:
        return tuple(_polygon_from_coordinates(rings) for rings in self.coordinates)


AreaGeometry = PolygonGeometry | MultiPolygonGeometry


class RouteProperties(BaseModel):
    model_config = ConfigDict(frozen=True)

    duration_s: float
    distance_m: float


class RouteFeature(gj.Feature[gj.LineString, RouteProperties]):
    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_route(cls, route: Route) -> Self:
        return cls(
            type="Feature",
            geometry=gj.LineString(
                type="LineString",
                coordinates=[_position(p) for p in route.geometry],
            ),
            properties=RouteProperties(
                duration_s=route.duration.total_seconds(),
                distance_m=route.distance_m,
            ),
        )


class IsochroneProperties(BaseModel):
    model_config = ConfigDict(frozen=True)

    duration_s: float


class IsochroneFeature(gj.Feature[AreaGeometry, IsochroneProperties]):
    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_isochrone(cls, isochrone: Isochrone) -> Self:
        polygons = isochrone.area.polygons
        geometry: AreaGeometry = (
            PolygonGeometry.from_polygon(polygons[0])
            if len(polygons) == 1
            else MultiPolygonGeometry.from_polygons(polygons)
        )
        return cls(
            type="Feature",
            geometry=geometry,
            properties=IsochroneProperties(
                duration_s=isochrone.duration.total_seconds(),
            ),
        )


class IsochroneCollection(gj.FeatureCollection[IsochroneFeature]):
    model_config = ConfigDict(frozen=True)

    @classmethod
    def from_isochrones(cls, isochrones: Sequence[Isochrone]) -> Self:
        return cls(
            type="FeatureCollection",
            features=[IsochroneFeature.from_isochrone(i) for i in isochrones],
        )
