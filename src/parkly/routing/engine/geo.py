import math

from parkly.routing.types import LatLon, Polyline

EARTH_RADIUS_M = 6_371_008.8
_METERS_PER_DEGREE_LAT = math.pi * EARTH_RADIUS_M / 180.0


def haversine_m(a: LatLon, b: LatLon) -> float:
    phi1, phi2 = math.radians(a.lat), math.radians(b.lat)
    dphi = phi2 - phi1
    dlambda = math.radians(b.lon - a.lon)
    h = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def polyline_length_m(polyline: Polyline) -> float:
    return sum(haversine_m(a, b) for a, b in zip(polyline, polyline[1:], strict=False))


def meters_per_degree_lon(lat: float) -> float:
    return _METERS_PER_DEGREE_LAT * max(math.cos(math.radians(lat)), 1e-6)


def offset_m(point: LatLon, *, north_m: float, east_m: float) -> LatLon:
    lat = point.lat + north_m / _METERS_PER_DEGREE_LAT
    lon = point.lon + east_m / meters_per_degree_lon(point.lat)
    return LatLon(lat=max(-90.0, min(90.0, lat)), lon=max(-180.0, min(180.0, lon)))


def project_coordinates(
    origin: LatLon,
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> tuple[float, float]:
    x1, y1 = _local_xy(origin, start_lat, start_lon)
    x2, y2 = _local_xy(origin, end_lat, end_lon)
    dx, dy = x2 - x1, y2 - y1
    squared = dx * dx + dy * dy
    if squared == 0.0:
        return 0.0, math.hypot(x1, y1)
    t = max(0.0, min(1.0, -(x1 * dx + y1 * dy) / squared))
    x, y = x1 + t * dx, y1 + t * dy
    return t, math.hypot(x, y)


def _local_xy(origin: LatLon, lat: float, lon: float) -> tuple[float, float]:
    east = math.radians(lon - origin.lon) * math.cos(math.radians(origin.lat)) * EARTH_RADIUS_M
    north = math.radians(lat - origin.lat) * EARTH_RADIUS_M
    return east, north
