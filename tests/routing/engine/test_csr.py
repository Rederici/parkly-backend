import numpy as np
import pytest

from parkly.routing.engine import RoadClass, RoadNetwork, RoadNode, build_graph
from parkly.routing.engine.builder import ROAD_CLASS_ORDER
from parkly.routing.types import TravelMode

from .conftest import WALKING, A, B, line, network, node_index, segment, square


class TestStorage:
    def test_builds_offsets_and_directed_edges(self) -> None:
        graph = build_graph(square())

        assert graph.node_count == 4
        assert graph.edge_count == 8
        assert graph.offsets[0] == 0
        assert graph.offsets[-1] == graph.edge_count
        assert list(graph.offsets) == sorted(graph.offsets)

    def test_outgoing_edges_are_contiguous_slices(self) -> None:
        network = square()
        graph = build_graph(network)
        view = graph.view(TravelMode.DRIVING)
        node = node_index(network, "A")

        outgoing = view.outgoing(node)

        assert len(outgoing) == 2
        assert set(outgoing.targets.tolist()) == {
            node_index(network, "B"),
            node_index(network, "D"),
        }

    def test_edge_identifiers_are_unique_and_match_csr_indices(self) -> None:
        graph = build_graph(square())

        assert graph.edge_ids.tolist() == list(range(graph.edge_count))

    def test_segment_keys_are_not_csr_indices(self) -> None:
        graph = build_graph(square())

        assert graph.segment_keys == ("ab", "be", "ed", "da")
        assert all(isinstance(key, str) for key in graph.segment_keys)

    def test_segment_to_edges_mapping_is_complete(self) -> None:
        graph = build_graph(square())

        mapped = sum(len(graph.segment_edges(index)) for index in range(graph.segment_count))

        assert mapped == graph.edge_count

    def test_weights_are_read_only(self) -> None:
        graph = build_graph(square())

        with pytest.raises(ValueError):
            graph.weights[TravelMode.DRIVING][0] = 1.0  # type: ignore[index]

    def test_array_dtypes_are_compact(self) -> None:
        graph = build_graph(square())

        assert graph.offsets.dtype == np.int32
        assert graph.targets.dtype == np.int32
        assert graph.lengths_m.dtype == np.float64


class TestDirection:
    def test_bidirectional_segment_produces_two_edges(self) -> None:
        graph = build_graph(square())

        assert len(graph.segment_edges(0)) == 2
        assert set(graph.reversed[list(graph.segment_edges(0))].tolist()) == {False, True}

    def test_one_way_segment_produces_one_edge(self) -> None:
        graph = build_graph(line(oneway=True))

        assert len(graph.segment_edges(0)) == 1
        assert not bool(graph.reversed[graph.segment_edges(0)[0]])

    def test_reverse_edge_has_reversed_geometry_direction(self) -> None:
        network = square()
        graph = build_graph(network)
        view = graph.view(TravelMode.DRIVING)
        forward = graph.segment_edges(0)[0]
        backward = graph.segment_edges(0)[1]

        forward_info = view.describe_edge(forward)
        backward_info = view.describe_edge(backward)

        assert (forward_info.start_m, forward_info.end_m) == (0.0, forward_info.length_m)
        assert (backward_info.start_m, backward_info.end_m) == (backward_info.length_m, 0.0)


class TestAttributes:
    def test_geometry_is_stored_outside_csr(self) -> None:
        network = square()
        graph = build_graph(network)

        assert graph.geometry.polyline(0) == network.segments[0].geometry

    def test_edge_points_to_its_segment_geometry(self) -> None:
        network = square()
        graph = build_graph(network)

        for segment_index, road_segment in enumerate(network.segments):
            for edge_id in graph.segment_edges(segment_index):
                assert graph.segment_ids[edge_id] == segment_index
                assert graph.geometry.polyline(int(graph.segment_ids[edge_id])) == road_segment.geometry

    def test_road_class_and_speed_limit_are_kept_per_edge(self) -> None:
        graph = build_graph(square())
        edge = graph.segment_edges(0)[0]

        assert ROAD_CLASS_ORDER[int(graph.road_classes[edge])] is RoadClass.RESIDENTIAL
        assert graph.speed_limits_kph[edge] == pytest.approx(30.0)

    def test_access_mask_tracks_modes_of_each_direction(self) -> None:
        graph = build_graph(line(oneway=True))
        forward = graph.segment_edges(0)[0]

        assert (
            int(graph.access_mask[forward]) == graph.mode_bits[TravelMode.DRIVING] | graph.mode_bits[TravelMode.WALKING]
        )

    def test_inaccessible_mode_has_infinite_weight(self) -> None:
        walking_only = network(
            {"A": A, "B": B},
            [segment("ab", "A", "B", (A, B), forward=WALKING, backward=WALKING)],
        )
        graph = build_graph(walking_only)
        edge = graph.segment_edges(0)[0]

        assert not np.isfinite(graph.view(TravelMode.DRIVING).weights[edge])
        assert np.isfinite(graph.view(TravelMode.WALKING).weights[edge])

    def test_modes_have_independent_weight_arrays(self) -> None:
        graph = build_graph(square())

        driving = graph.view(TravelMode.DRIVING)
        walking = graph.view(TravelMode.WALKING)

        assert np.all(walking.weights > driving.weights)

    def test_unsupported_mode_raises(self) -> None:
        graph = build_graph(square())

        with pytest.raises(Exception, match="не поддерживается"):
            graph.view("flying")  # type: ignore[arg-type]


class TestValidation:
    def test_rejects_empty_network(self) -> None:
        with pytest.raises(ValueError, match="вершин"):
            build_graph(RoadNetwork((), ()))

    def test_rejects_duplicate_node_keys(self) -> None:
        road = RoadNetwork(
            (RoadNode("A", A), RoadNode("A", B)),
            (segment("ab", "A", "A", (A, B)),),
        )

        with pytest.raises(ValueError, match="Дублирующийся"):
            build_graph(road)

    def test_rejects_duplicate_segment_keys(self) -> None:
        road = network(
            {"A": A, "B": B},
            [segment("ab", "A", "B", (A, B)), segment("ab", "A", "B", (A, B))],
        )

        with pytest.raises(ValueError, match="Дублирующийся"):
            build_graph(road)

    def test_rejects_segment_with_missing_node(self) -> None:
        road = network(
            {"A": A},
            [segment("ab", "A", "B", (A, B))],
        )

        with pytest.raises(ValueError, match="отсутствующую вершину"):
            build_graph(road)

    def test_rejects_custom_weights_with_wrong_length(self) -> None:
        graph = build_graph(square())

        with pytest.raises(ValueError, match="по одному значению"):
            graph.view(TravelMode.DRIVING, weights=np.zeros(1))

    def test_rejects_negative_custom_weights(self) -> None:
        graph = build_graph(square())

        with pytest.raises(ValueError, match="отрицательными"):
            graph.view(TravelMode.DRIVING, weights=np.full(graph.edge_count, -1.0))
