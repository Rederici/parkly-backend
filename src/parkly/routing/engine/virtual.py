from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

from parkly.routing.types import LatLon

from .csr import CsrView, EdgeInfo, OutgoingEdges
from .resolver import Snap


@dataclass(frozen=True, slots=True)
class VirtualEdge:
    segment_index: int
    start_m: float
    end_m: float
    length_m: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class VirtualNode:
    location: LatLon
    outgoing: OutgoingEdges


@dataclass(frozen=True, slots=True)
class VirtualGraph:
    base: CsrView
    nodes: tuple[VirtualNode, ...]
    edges: tuple[VirtualEdge, ...]
    extra_outgoing: Mapping[int, OutgoingEdges]

    @property
    def node_count(self) -> int:
        return self.base.node_count + len(self.nodes)

    @property
    def edge_count(self) -> int:
        return self.base.edge_count + len(self.edges)

    @property
    def max_speed_mps(self) -> float:
        return self.base.max_speed_mps

    def outgoing(self, node: int) -> OutgoingEdges:
        if node < self.base.node_count:
            extra = self.extra_outgoing.get(node)
            return self.base.outgoing(node) if extra is None else extra
        return self.nodes[node - self.base.node_count].outgoing

    def location(self, node: int) -> LatLon:
        if node < self.base.node_count:
            return self.base.location(node)
        return self.nodes[node - self.base.node_count].location

    def describe_edge(self, edge_id: int) -> EdgeInfo:
        if edge_id < self.base.edge_count:
            return self.base.describe_edge(edge_id)
        edge = self.edges[edge_id - self.base.edge_count]
        return EdgeInfo(
            segment_index=edge.segment_index,
            start_m=edge.start_m,
            end_m=edge.end_m,
            length_m=edge.length_m,
            duration_s=edge.duration_s,
        )


@dataclass(slots=True)
class _Arc:
    target: int
    weight: float
    edge_id: int
    length_m: float


class VirtualGraphBuilder:
    def __init__(self, base: CsrView) -> None:
        self._base = base
        self._snaps: list[Snap] = []
        self._snap_nodes: dict[tuple[int, float], int] = {}
        self._arcs: list[list[_Arc]] = []
        self._edges: list[VirtualEdge] = []
        self._extra: dict[int, list[_Arc]] = {}

    def add(self, snap: Snap) -> int:
        key = (snap.segment_index, round(snap.position_m, 3))
        cached = self._snap_nodes.get(key)
        if cached is not None:
            return cached
        node = self._base.node_count + len(self._snaps)
        self._snaps.append(snap)
        self._snap_nodes[key] = node
        self._arcs.append([])
        return node

    def build(self) -> VirtualGraph:
        for node, snap in enumerate(self._snaps):
            self._connect_position(self._base.node_count + node, snap)
        self._connect_same_segment()
        return VirtualGraph(
            base=self._base,
            nodes=tuple(
                VirtualNode(
                    location=snap.location,
                    outgoing=_outgoing(self._arcs[index]),
                )
                for index, snap in enumerate(self._snaps)
            ),
            edges=tuple(self._edges),
            extra_outgoing=MappingProxyType(
                {node: _combine(self._base.outgoing(node), arcs) for node, arcs in self._extra.items()}
            ),
        )

    def _connect_position(self, virtual_node: int, snap: Snap) -> None:
        length = snap.length_m
        if snap.forward_edge_id is not None:
            weight = float(self._base.weights[snap.forward_edge_id])
            remaining = length - snap.position_m
            self._arc(
                virtual_node, snap.segment_index, snap.position_m, length, remaining, weight, _ratio(remaining, length)
            )
            source = int(self._base.graph.segment_sources[snap.segment_index])
            self._arc(
                source,
                snap.segment_index,
                0.0,
                snap.position_m,
                snap.position_m,
                weight,
                _ratio(snap.position_m, length),
                target=virtual_node,
            )

        if snap.backward_edge_id is not None:
            weight = float(self._base.weights[snap.backward_edge_id])
            target = int(self._base.graph.segment_targets[snap.segment_index])
            self._arc(
                virtual_node,
                snap.segment_index,
                snap.position_m,
                0.0,
                snap.position_m,
                weight,
                _ratio(snap.position_m, length),
            )
            self._arc(
                target,
                snap.segment_index,
                length,
                snap.position_m,
                length - snap.position_m,
                weight,
                _ratio(length - snap.position_m, length),
                target=virtual_node,
            )

    def _connect_same_segment(self) -> None:
        groups: dict[int, list[tuple[float, int, Snap]]] = {}
        for node, snap in enumerate(self._snaps):
            groups.setdefault(snap.segment_index, []).append((snap.position_m, self._base.node_count + node, snap))

        for positions in groups.values():
            if len(positions) < 2:
                continue
            positions.sort(key=lambda item: item[0])
            for (start_m, start_node, snap), (end_m, end_node, _) in zip(positions, positions[1:], strict=False):
                length = snap.length_m
                if snap.forward_edge_id is not None:
                    weight = float(self._base.weights[snap.forward_edge_id])
                    self._arc(
                        start_node,
                        snap.segment_index,
                        start_m,
                        end_m,
                        end_m - start_m,
                        weight,
                        _ratio(end_m - start_m, length),
                        target=end_node,
                    )
                if snap.backward_edge_id is not None:
                    weight = float(self._base.weights[snap.backward_edge_id])
                    self._arc(
                        end_node,
                        snap.segment_index,
                        end_m,
                        start_m,
                        end_m - start_m,
                        weight,
                        _ratio(end_m - start_m, length),
                        target=start_node,
                    )

    def _arc(
        self,
        source: int,
        segment_index: int,
        start_m: float,
        end_m: float,
        length_m: float,
        total_weight: float,
        ratio: float,
        *,
        target: int | None = None,
    ) -> None:
        if target is None:
            target = self._endpoint(segment_index, end_m)
        edge_id = self._base.edge_count + len(self._edges)
        duration = total_weight * ratio
        self._edges.append(
            VirtualEdge(
                segment_index=segment_index,
                start_m=start_m,
                end_m=end_m,
                length_m=length_m,
                duration_s=duration,
            )
        )
        arc = _Arc(target=target, weight=duration, edge_id=edge_id, length_m=length_m)
        if source >= self._base.node_count:
            self._arcs[source - self._base.node_count].append(arc)
        else:
            self._extra.setdefault(source, []).append(arc)

    def _endpoint(self, segment_index: int, end_m: float) -> int:
        length = self._base.geometry.length_m(segment_index)
        if end_m <= 0.0:
            return int(self._base.graph.segment_sources[segment_index])
        if end_m >= length:
            return int(self._base.graph.segment_targets[segment_index])
        raise ValueError("Промежуточная точка должна иметь явную цель")


def _ratio(part: float, total: float) -> float:
    if total <= 0.0:
        return 0.0
    return max(0.0, part) / total


def _outgoing(arcs: list[_Arc]) -> OutgoingEdges:
    if not arcs:
        return _empty()
    return OutgoingEdges(
        targets=np.asarray([arc.target for arc in arcs], dtype=np.int32),
        weights=np.asarray([arc.weight for arc in arcs], dtype=np.float64),
        edge_ids=np.asarray([arc.edge_id for arc in arcs], dtype=np.int32),
        lengths_m=np.asarray([arc.length_m for arc in arcs], dtype=np.float64),
    )


def _combine(base: OutgoingEdges, arcs: list[_Arc]) -> OutgoingEdges:
    extra = _outgoing(arcs)
    return OutgoingEdges(
        targets=np.concatenate((base.targets, extra.targets)).astype(np.int32),
        weights=np.concatenate((base.weights, extra.weights)).astype(np.float64),
        edge_ids=np.concatenate((base.edge_ids, extra.edge_ids)).astype(np.int32),
        lengths_m=np.concatenate((base.lengths_m, extra.lengths_m)).astype(np.float64),
    )


def _empty() -> OutgoingEdges:
    return OutgoingEdges(
        targets=np.empty(0, dtype=np.int32),
        weights=np.empty(0, dtype=np.float64),
        edge_ids=np.empty(0, dtype=np.int32),
        lengths_m=np.empty(0, dtype=np.float64),
    )
