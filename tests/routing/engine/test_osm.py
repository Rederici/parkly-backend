from pathlib import Path

import pytest

from parkly.routing.engine import LocalRoutingEngine, RoadClass, parse_osm_xml
from parkly.routing.engine.osm import load_osm_xml
from parkly.routing.types import LatLon, TravelMode

_WAY_PREFIX = '<way id="{identifier}">{nodes}{tags}</way>'


def osm(*, nodes: str, ways: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><osm version="0.6">{nodes}{ways}</osm>'


def node(identifier: int, lat: float, lon: float) -> str:
    return f'<node id="{identifier}" lat="{lat}" lon="{lon}"/>'


def way(identifier: int, refs: list[int], **tags: str) -> str:
    nodes = "".join(f'<nd ref="{ref}"/>' for ref in refs)
    tag_xml = "".join(f'<tag k="{key}" v="{value}"/>' for key, value in tags.items())
    return _WAY_PREFIX.format(identifier=identifier, nodes=nodes, tags=tag_xml)


def crossroads() -> str:
    return osm(
        nodes="".join(
            [
                node(1, 55.0, 37.0),
                node(2, 55.0, 37.001),
                node(3, 55.0, 37.002),
                node(4, 55.001, 37.002),
                node(5, 55.002, 37.002),
            ]
        ),
        ways="".join(
            [
                way(10, [1, 2, 3], highway="residential", name="Main"),
                way(11, [3, 4, 5], highway="primary"),
            ]
        ),
    )


class TestParsing:
    def test_merges_shape_points_between_junctions(self) -> None:
        network = parse_osm_xml(crossroads())

        assert [segment.key for segment in network.segments] == ["10:0", "11:0"]
        assert len(network.segments[0].geometry) == 3
        assert network.segments[0].source == 1
        assert network.segments[0].target == 3

    def test_keeps_only_graph_vertices_at_junctions_and_ends(self) -> None:
        network = parse_osm_xml(crossroads())

        assert {node.key for node in network.nodes} == {1, 3, 5}

    def test_keeps_way_attributes(self) -> None:
        network = parse_osm_xml(crossroads())
        first = network.segments[0]

        assert first.name == "Main"
        assert first.road_class is RoadClass.RESIDENTIAL

    def test_parses_speed_limit_in_mph(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="primary", maxspeed="30 mph"),
            )
        )

        assert network.segments[0].speed_limit_kph == pytest.approx(48.28032)

    def test_ignores_non_routable_ways(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="construction"),
            )
        )

        assert network.segments == ()

    def test_skips_chunks_with_missing_nodes(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0),
                ways=way(10, [1, 2], highway="residential"),
            )
        )

        assert network.segments == ()


class TestAccess:
    def test_default_residential_road_is_open_in_both_directions(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="residential"),
            )
        )
        segment = network.segments[0]

        assert segment.forward_access == frozenset(TravelMode)
        assert segment.backward_access == frozenset(TravelMode)

    def test_one_way_restricts_driving_but_not_walking(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="residential", oneway="yes"),
            )
        )
        segment = network.segments[0]

        assert TravelMode.DRIVING in segment.forward_access
        assert TravelMode.DRIVING not in segment.backward_access
        assert TravelMode.WALKING in segment.backward_access

    def test_reverse_one_way_is_normalized(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="residential", oneway="-1"),
            )
        )
        segment = network.segments[0]

        assert segment.source == 2
        assert segment.target == 1
        assert segment.geometry[0].lon == pytest.approx(37.001)
        assert TravelMode.DRIVING in segment.forward_access

    def test_footway_is_closed_for_driving(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="footway"),
            )
        )
        segment = network.segments[0]

        assert TravelMode.DRIVING not in segment.access
        assert TravelMode.WALKING in segment.access

    def test_private_access_can_be_overridden_for_walking(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="residential", access="private", foot="yes"),
            )
        )
        segment = network.segments[0]

        assert TravelMode.DRIVING not in segment.access
        assert TravelMode.WALKING in segment.access

    def test_motor_vehicle_can_open_footway_for_driving(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="footway", motor_vehicle="yes"),
            )
        )
        segment = network.segments[0]

        assert TravelMode.DRIVING in segment.access

    def test_way_closed_for_all_modes_is_skipped(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="footway", foot="no"),
            )
        )

        assert network.segments == ()

    def test_roundabout_is_one_way(self) -> None:
        network = parse_osm_xml(
            osm(
                nodes=node(1, 55.0, 37.0) + node(2, 55.0, 37.001),
                ways=way(10, [1, 2], highway="tertiary", junction="roundabout"),
            )
        )
        segment = network.segments[0]

        assert TravelMode.DRIVING not in segment.backward_access


class TestFileLoading:
    def test_loads_network_from_xml_file(self, tmp_path: Path) -> None:
        path = tmp_path / "map.osm"
        path.write_text(crossroads(), encoding="utf-8")

        network = load_osm_xml(path)

        assert len(network.segments) == 2

    async def test_loaded_file_can_route(self, tmp_path: Path) -> None:
        path = tmp_path / "map.osm"
        path.write_text(crossroads(), encoding="utf-8")
        engine = LocalRoutingEngine.from_osm_xml(path)

        route = await engine.route(LatLon(55.0, 37.0), LatLon(55.002, 37.002), TravelMode.WALKING)

        assert route.distance_m > 0.0
        assert route.duration.total_seconds() > 0.0
