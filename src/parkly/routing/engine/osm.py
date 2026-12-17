"""Загрузка дорожного графа из OSM XML.

Модуль разбирает узлы и пути OSM, выделяет перекрёстки, объединяет промежуточные
shape-точки в геометрию сегмента и определяет доступность и направление движения.
"""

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
    """Внутреннее представление OSM way.

    Attributes:
        identifier: Идентификатор way в OSM.
        refs: Идентификаторы узлов в порядке way.
        tags: Теги way.
    """

    identifier: int
    refs: tuple[int, ...]
    tags: Mapping[str, str]


def load_osm_xml(path: str | Path) -> RoadNetwork:
    """Загружает дорожную сеть из OSM XML.

    Файл читается потоково через `ElementTree.iterparse`, поэтому большие
    экстракты не требуется целиком держать в памяти.

    Args:
        path: Путь к `.osm` файлу.

    Returns:
        Дорожная сеть, готовая для :func:`build_graph`.

    Examples:
        >>> network = load_osm_xml("map.osm")
        >>> len(network.segments) > 0
        True
    """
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
    """Разбирает OSM XML из строки или байтов.

    Args:
        data: Содержимое OSM XML.

    Returns:
        Дорожная сеть.

    Examples:
        >>> network = parse_osm_xml(osm_text)
    """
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
    """Возвращает идентификатор XML-элемента OSM.

    Args:
        element: Элемент `node` или `way`.

    Returns:
        Целочисленный идентификатор.
    """
    return int(element.attrib["id"])


def _node_coordinates(element: ElementTree.Element) -> tuple[float, float]:
    """Извлекает координаты OSM-узла.

    Args:
        element: XML-элемент `node`.

    Returns:
        Пару `(lat, lon)`.
    """
    return float(element.attrib["lat"]), float(element.attrib["lon"])


def _read_way(element: ElementTree.Element) -> _Way:
    """Читает ссылки на узлы и теги OSM way.

    Args:
        element: XML-элемент `way`.

    Returns:
        Внутреннее представление way.
    """
    refs = tuple(int(child.attrib["ref"]) for child in element.findall("nd"))
    tags = {child.attrib["k"]: child.attrib["v"] for child in element.findall("tag")}
    return _Way(identifier=_element_id(element), refs=refs, tags=tags)


def _build_network(
    nodes: Mapping[int, tuple[float, float]],
    ways: list[_Way],
) -> RoadNetwork:
    """Преобразует разобранные OSM-элементы в дорожную сеть.

    Узлы, используемые несколькими way или повторяющиеся внутри way,
    становятся вершинами графа. Остальные узлы остаются shape-точками
    геометрии сегмента.

    Args:
        nodes: Координаты OSM-узлов.
        ways: Разобранные OSM way.

    Returns:
        Дорожная сеть.
    """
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
    """Проверяет, что way пригоден для маршрутизации.

    Args:
        tags: Теги way.

    Returns:
        `True`, если way содержит поддерживаемый `highway` и не является
        строительным/площадным объектом.
    """
    highway = tags.get("highway")
    if highway is None or highway in _EXCLUDED_HIGHWAYS:
        return False
    if tags.get("area", "").lower() in _ALLOWED_VALUES:
        return False
    return highway in _HIGHWAY_CLASSES


def _normalized_refs(way: _Way) -> tuple[int, ...]:
    """Нормализует порядок узлов для oneway=-1.

    Args:
        way: OSM way.

    Returns:
        Узлы без подряд идущих дубликатов; для `oneway=-1` порядок развёрнут.
    """
    refs = _dedupe_refs(way.refs)
    if way.tags.get("oneway", "").lower() in _REVERSE_VALUES:
        return tuple(reversed(refs))
    return refs


def _dedupe_refs(refs: tuple[int, ...]) -> tuple[int, ...]:
    """Удаляет подряд идущие повторяющиеся ссылки на узлы.

    Args:
        refs: Ссылки на узлы.

    Returns:
        Кортеж без соседних дубликатов.
    """
    result: list[int] = []
    for ref in refs:
        if not result or result[-1] != ref:
            result.append(ref)
    return tuple(result)


def _split_way(refs: tuple[int, ...], usage: Mapping[int, int]) -> list[tuple[int, ...]]:
    """Разбивает way на участки между значимыми узлами.

    Значимыми считаются концы way и узлы, используемые более одного раза
    (перекрёстки и разветвления).

    Args:
        refs: Ссылки на узлы.
        usage: Количество использований каждого узла.

    Returns:
        Список участков; каждый участок содержит минимум два узла.
    """
    if len(refs) < 2:
        return []
    breakpoints = [0]
    breakpoints.extend(index for index in range(1, len(refs) - 1) if usage[refs[index]] > 1)
    breakpoints.append(len(refs) - 1)
    return [refs[start : end + 1] for start, end in zip(breakpoints, breakpoints[1:], strict=False) if end > start]


def _geometry(chunk: tuple[int, ...], nodes: Mapping[int, tuple[float, float]]) -> Polyline | None:
    """Строит геометрию участка way.

    Args:
        chunk: Участок way.
        nodes: Координаты узлов.

    Returns:
        Ломаную или `None`, если хотя бы одного узла нет в данных.
    """
    if any(ref not in nodes for ref in chunk):
        return None
    return tuple(LatLon(*nodes[ref]) for ref in chunk)


def _location(ref: int, nodes: Mapping[int, tuple[float, float]]) -> LatLon:
    """Возвращает координаты узла по идентификатору.

    Args:
        ref: Идентификатор OSM-узла.
        nodes: Координаты узлов.

    Returns:
        Координаты :class:`LatLon`.
    """
    lat, lon = nodes[ref]
    return LatLon(lat, lon)


def _way_access(tags: Mapping[str, str]) -> tuple[frozenset[TravelMode], frozenset[TravelMode]]:
    """Определяет доступность way по режимам и направлениям.

    Учитывает общие и режимные теги доступа, oneway и отдельные правила
    для пешеходов.

    Args:
        tags: Теги OSM way.

    Returns:
        Пару множеств режимов: доступные в прямом и обратном направлениях.
    """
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
        allows_walking_both_ways = (
            direction == 0 or foot_one_way in _TWO_WAY_VALUES or foot_one_way not in _ONE_WAY_VALUES
        )
        if allows_walking_both_ways:
            forward.add(TravelMode.WALKING)
            backward.add(TravelMode.WALKING)
        elif direction > 0:
            forward.add(TravelMode.WALKING)
        else:
            backward.add(TravelMode.WALKING)

    return frozenset(forward), frozenset(backward)


def _mode_allowed(tags: Mapping[str, str], keys: tuple[str, ...], default: bool) -> bool:
    """Проверяет доступность режима по тегам OSM.

    Args:
        tags: Теги way.
        keys: Ключи тегов в порядке приоритета.
        default: Значение по умолчанию, если теги не заданы.

    Returns:
        `True`, если движение разрешено.
    """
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
    """Определяет направление oneway.

    Args:
        tags: Теги way.

    Returns:
        `1` для прямого oneway, `-1` для обратного, `0` для двустороннего.
    """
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
    """Разбирает значение `maxspeed`.

    Поддерживает км/ч, mph и knots; специальные значения вроде `none`
    игнорируются, а `walk` превращается в 5 км/ч.

    Args:
        value: Строка тега `maxspeed` или `None`.

    Returns:
        Ограничение в км/ч или `None`.
    """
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
