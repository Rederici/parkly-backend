import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from parkly.routing.types import LatLon, Polyline, TravelMode

from .source import RoadClass, RoadNetwork, RoadNode, RoadSegment

_EXCLUDED_HIGHWAYS = frozenset(
    {
        "abandoned",
        "bridleway",
        "bus_guideway",
        "bus_stop",
        "construction",
        "corridor",
        "elevator",
        "escape",
        "platform",
        "proposed",
        "raceway",
        "rest_area",
        "services",
    }
)
_DRIVING_HIGHWAYS = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "road",
        "residential",
        "living_street",
        "service",
        "track",
    }
)
_WALKING_HIGHWAYS = frozenset(
    {
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "road",
        "residential",
        "living_street",
        "service",
        "track",
        "path",
        "footway",
        "pedestrian",
        "cycleway",
        "steps",
    }
)
_HIGHWAY_CLASSES: dict[str, RoadClass] = {
    "motorway": RoadClass.MOTORWAY,
    "motorway_link": RoadClass.MOTORWAY,
    "trunk": RoadClass.TRUNK,
    "trunk_link": RoadClass.TRUNK,
    "primary": RoadClass.PRIMARY,
    "primary_link": RoadClass.PRIMARY,
    "secondary": RoadClass.SECONDARY,
    "secondary_link": RoadClass.SECONDARY,
    "tertiary": RoadClass.TERTIARY,
    "tertiary_link": RoadClass.TERTIARY,
    "unclassified": RoadClass.ROAD,
    "road": RoadClass.ROAD,
    "residential": RoadClass.RESIDENTIAL,
    "living_street": RoadClass.LIVING_STREET,
    "service": RoadClass.SERVICE,
    "track": RoadClass.TRACK,
    "path": RoadClass.PATH,
    "footway": RoadClass.FOOTWAY,
    "pedestrian": RoadClass.PEDESTRIAN,
    "cycleway": RoadClass.CYCLEWAY,
    "steps": RoadClass.STEPS,
}
_ALLOWED_VALUES = frozenset({"yes", "true", "1", "designated", "permissive", "destination", "delivery", "customs"})
_DENIED_VALUES = frozenset({"no", "false", "0", "private", "customers", "agricultural", "forestry", "military"})
_ONE_WAY_VALUES = frozenset({"yes", "true", "1"})
_REVERSE_VALUES = frozenset({"-1", "reverse"})
_TWO_WAY_VALUES = frozenset({"no", "false", "0"})
_SPEED_PATTERN = re.compile(r"(\d+(?:\.\d+)?)")


@dataclass(frozen=True, slots=True)
class _Way:
    identifier: int
    refs: tuple[int, ...]
    tags: Mapping[str, str]


def load_osm_xml(path: str | Path) -> RoadNetwork:
    nodes: dict[int, tuple[float, float]] = {}
    ways: list[_Way] = []
    for _, element in ElementTree.iterparse(path, events=("end",)):
        if element.tag == "node":
            nodes[_element_id(element)] = _node_coordinates(element)
            element.clear()
        elif element.tag == "way":
            ways.append(_read_way(element))
            element.clear()
    return _build_network(nodes, ways)


def parse_osm_xml(data: str | bytes) -> RoadNetwork:
    root = ElementTree.fromstring(data)
    nodes: dict[int, tuple[float, float]] = {}
    ways: list[_Way] = []
    for element in root:
        if element.tag == "node":
            nodes[_element_id(element)] = _node_coordinates(element)
        elif element.tag == "way":
            ways.append(_read_way(element))
    return _build_network(nodes, ways)


def _element_id(element: ElementTree.Element) -> int:
    return int(element.attrib["id"])


def _node_coordinates(element: ElementTree.Element) -> tuple[float, float]:
    return float(element.attrib["lat"]), float(element.attrib["lon"])


def _read_way(element: ElementTree.Element) -> _Way:
    refs = tuple(int(child.attrib["ref"]) for child in element.findall("nd"))
    tags = {child.attrib["k"]: child.attrib["v"] for child in element.findall("tag")}
    return _Way(identifier=_element_id(element), refs=refs, tags=tags)


def _build_network(
    nodes: Mapping[int, tuple[float, float]],
    ways: list[_Way],
) -> RoadNetwork:
    accepted = [way for way in ways if _is_routable(way.tags) and len(way.refs) >= 2]
    usage = Counter(ref for way in accepted for ref in way.refs)

    network_nodes: dict[int, RoadNode] = {}
    segments: list[RoadSegment] = []

    for way in accepted:
        refs = _normalized_refs(way)
        forward_access, backward_access = _way_access(way.tags)
        if not forward_access and not backward_access:
            continue
        speed_limit = _parse_speed_limit(way.tags.get("maxspeed"))
        road_class = _HIGHWAY_CLASSES[way.tags["highway"]]

        for chunk_number, chunk in enumerate(_split_way(refs, usage)):
            geometry = _geometry(chunk, nodes)
            if geometry is None:
                continue
            for ref in (chunk[0], chunk[-1]):
                network_nodes.setdefault(ref, RoadNode(key=ref, location=_location(ref, nodes)))
            segments.append(
                RoadSegment(
                    key=f"{way.identifier}:{chunk_number}",
                    source=chunk[0],
                    target=chunk[-1],
                    geometry=geometry,
                    road_class=road_class,
                    forward_access=forward_access,
                    backward_access=backward_access,
                    speed_limit_kph=speed_limit,
                    name=way.tags.get("name"),
                )
            )

    return RoadNetwork.create(tuple(network_nodes.values()), segments)


def _is_routable(tags: Mapping[str, str]) -> bool:
    highway = tags.get("highway")
    if highway is None or highway in _EXCLUDED_HIGHWAYS:
        return False
    if tags.get("area", "").lower() in _ALLOWED_VALUES:
        return False
    return highway in _HIGHWAY_CLASSES


def _normalized_refs(way: _Way) -> tuple[int, ...]:
    refs = _dedupe_refs(way.refs)
    if way.tags.get("oneway", "").lower() in _REVERSE_VALUES:
        return tuple(reversed(refs))
    return refs


def _dedupe_refs(refs: tuple[int, ...]) -> tuple[int, ...]:
    result: list[int] = []
    for ref in refs:
        if not result or result[-1] != ref:
            result.append(ref)
    return tuple(result)


def _split_way(refs: tuple[int, ...], usage: Mapping[int, int]) -> list[tuple[int, ...]]:
    if len(refs) < 2:
        return []
    breakpoints = [0]
    breakpoints.extend(index for index in range(1, len(refs) - 1) if usage[refs[index]] > 1)
    breakpoints.append(len(refs) - 1)
    return [refs[start : end + 1] for start, end in zip(breakpoints, breakpoints[1:], strict=False) if end > start]


def _geometry(chunk: tuple[int, ...], nodes: Mapping[int, tuple[float, float]]) -> Polyline | None:
    if any(ref not in nodes for ref in chunk):
        return None
    return tuple(LatLon(*nodes[ref]) for ref in chunk)


def _location(ref: int, nodes: Mapping[int, tuple[float, float]]) -> LatLon:
    lat, lon = nodes[ref]
    return LatLon(lat, lon)


def _way_access(tags: Mapping[str, str]) -> tuple[frozenset[TravelMode], frozenset[TravelMode]]:
    highway = tags["highway"]
    direction = _one_way_direction(tags)
    if direction < 0:
        # Геометрия и порядок опорных точек уже развёрнуты в _normalized_refs.
        direction = 1
    driving = _mode_allowed(tags, ("motorcar", "motor_vehicle", "vehicle", "access"), highway in _DRIVING_HIGHWAYS)
    walking = _mode_allowed(tags, ("foot", "access"), highway in _WALKING_HIGHWAYS)

    forward: set[TravelMode] = set()
    backward: set[TravelMode] = set()

    if driving:
        if direction >= 0:
            forward.add(TravelMode.DRIVING)
        if direction <= 0:
            backward.add(TravelMode.DRIVING)

    if walking:
        foot_one_way = tags.get("oneway:foot", "").lower()
        if direction == 0 or foot_one_way in _TWO_WAY_VALUES or foot_one_way not in _ONE_WAY_VALUES:
            forward.add(TravelMode.WALKING)
            backward.add(TravelMode.WALKING)
        elif direction > 0:
            forward.add(TravelMode.WALKING)
        else:
            backward.add(TravelMode.WALKING)

    return frozenset(forward), frozenset(backward)


def _mode_allowed(tags: Mapping[str, str], keys: tuple[str, ...], default: bool) -> bool:
    for key in keys:
        value = tags.get(key)
        if value is not None:
            normalized = value.lower()
            if normalized in _ALLOWED_VALUES:
                return True
            if normalized in _DENIED_VALUES:
                return False
    return default


def _one_way_direction(tags: Mapping[str, str]) -> int:
    value = tags.get("oneway", "").lower()
    if value in _REVERSE_VALUES:
        return -1
    if value in _ONE_WAY_VALUES:
        return 1
    if value in _TWO_WAY_VALUES:
        return 0
    if tags.get("junction", "").lower() in {"roundabout", "circular"}:
        return 1
    if tags["highway"] in {"motorway", "motorway_link"}:
        return 1
    return 0


def _parse_speed_limit(value: str | None) -> float | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in {"none", "signals", "variable", "walk"}:
        return 5.0 if normalized == "walk" else None
    match = _SPEED_PATTERN.search(normalized)
    if match is None:
        return None
    speed = float(match.group(1))
    if "mph" in normalized:
        speed *= 1.609344
    elif "knot" in normalized:
        speed *= 1.852
    return speed if speed > 0.0 else None
