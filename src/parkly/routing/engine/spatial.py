from collections.abc import Sequence
from threading import Lock
from typing import Protocol

import rtree.index

from parkly.routing.types import LatLon

from .geo import meters_per_degree_lon
from .geometry import GeometryStore

_METERS_PER_DEGREE_LAT = 111_320.0


class SpatialIndex(Protocol):
    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]: ...

    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]: ...


class RTreeSpatialIndex:
    def __init__(self, geometry: GeometryStore) -> None:
        self._index = rtree.index.Index()
        self._lock = Lock()
        for segment_index in range(geometry.segment_count):
            self._insert(geometry, segment_index)

    def candidates(self, point: LatLon, *, radius_m: float) -> Sequence[int]:
        lat_delta = radius_m / _METERS_PER_DEGREE_LAT
        lon_delta = radius_m / meters_per_degree_lon(point.lat)
        return self.search_bounds(
            point.lat - lat_delta,
            point.lon - lon_delta,
            point.lat + lat_delta,
            point.lon + lon_delta,
        )

    def search_bounds(
        self,
        min_lat: float,
        min_lon: float,
        max_lat: float,
        max_lon: float,
    ) -> Sequence[int]:
        with self._lock:
            return tuple(self._index.intersection((min_lon, min_lat, max_lon, max_lat)))

    def _insert(self, geometry: GeometryStore, segment_index: int) -> None:
        min_lat, min_lon, max_lat, max_lon = geometry.bounds(segment_index)
        self._index.insert(segment_index, (min_lon, min_lat, max_lon, max_lat))
