from parkly.routing.types import LatLon, Polyline


def decode_polyline6(encoded: str) -> Polyline:
    """Декодирует polyline с точностью 6 знаков."""
    points: list[LatLon] = []
    index = lat = lon = 0
    n = len(encoded)
    while index < n:
        for is_lat in (True, False):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lat:
                lat += delta
            else:
                lon += delta
        points.append(LatLon(lat / 1e6, lon / 1e6))
    return tuple(points)
