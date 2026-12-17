from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from parkly.routing.exceptions import UnsupportedTravelMode
from parkly.routing.types import LatLon, TravelMode

from .geometry import FloatArray, GeometryStore, IntArray
from .source import SegmentKey


@dataclass(frozen=True, slots=True)
class OutgoingEdges:
    targets: IntArray
    weights: FloatArray
    edge_ids: IntArray
    lengths_m: FloatArray

    def __len__(self) -> int:
        return len(self.targets)


@dataclass(frozen=True, slots=True)
class EdgeInfo:
    segment_index: int
    start_m: float
    end_m: float
    length_m: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class CsrGraph:
    offsets: IntArray
    targets: IntArray
    edge_ids: IntArray
    edge_sources: IntArray
    segment_ids: IntArray
    reversed: NDArray[np.bool_]
    lengths_m: FloatArray
    weights: Mapping[TravelMode, FloatArray]
    max_speed_mps: Mapping[TravelMode, float]
    geometry: GeometryStore
    node_lat: FloatArray
    node_lon: FloatArray
    segment_keys: tuple[SegmentKey, ...]
    segment_sources: IntArray
    segment_targets: IntArray
    segment_edge_offsets: IntArray
    segment_edge_ids: IntArray
    access_mask: NDArray[np.uint32]
    mode_bits: Mapping[TravelMode, int]
    road_classes: NDArray[np.int8]
    speed_limits_kph: FloatArray

    @property
    def node_count(self) -> int:
        return len(self.node_lat)

    @property
    def edge_count(self) -> int:
        return len(self.targets)

    @property
    def segment_count(self) -> int:
        return len(self.segment_keys)

    def view(self, mode: TravelMode, *, weights: FloatArray | None = None) -> CsrView:
        try:
            base_weights = self.weights[mode]
            max_speed_mps = self.max_speed_mps[mode]
        except KeyError:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом") from None
        if weights is not None and len(weights) != self.edge_count:
            raise ValueError("Массив весов должен содержать по одному значению на ребро")
        if weights is not None and np.any(weights < 0.0):
            raise ValueError("Веса рёбер не могут быть отрицательными")
        return CsrView(
            graph=self,
            mode=mode,
            weights=base_weights if weights is None else weights,
            max_speed_mps=max_speed_mps if weights is None else self._max_speed_mps(weights),
        )

    def _max_speed_mps(self, weights: FloatArray) -> float:
        # Динамические веса могут быть быстрее базовых, поэтому эвристика
        # должна опираться на фактический верхний предел скорости.
        if np.any(weights == 0.0):
            return float("inf")
        finite = np.isfinite(weights)
        if not np.any(finite):
            return 0.0
        return float(np.max(self.lengths_m[finite] / weights[finite]))

    def location(self, node: int) -> LatLon:
        return LatLon(float(self.node_lat[node]), float(self.node_lon[node]))

    def segment_edges(self, segment_index: int) -> tuple[int, ...]:
        start = int(self.segment_edge_offsets[segment_index])
        end = int(self.segment_edge_offsets[segment_index + 1])
        return tuple(int(edge_id) for edge_id in self.segment_edge_ids[start:end])

    def edge_weight(self, edge_id: int, mode: TravelMode) -> float:
        try:
            return float(self.weights[mode][edge_id])
        except KeyError:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом") from None


@dataclass(frozen=True, slots=True)
class CsrView:
    graph: CsrGraph
    mode: TravelMode
    weights: FloatArray
    max_speed_mps: float

    @property
    def node_count(self) -> int:
        return self.graph.node_count

    @property
    def edge_count(self) -> int:
        return self.graph.edge_count

    @property
    def geometry(self) -> GeometryStore:
        return self.graph.geometry

    def outgoing(self, node: int) -> OutgoingEdges:
        start = int(self.graph.offsets[node])
        end = int(self.graph.offsets[node + 1])
        return OutgoingEdges(
            targets=self.graph.targets[start:end],
            weights=self.weights[start:end],
            edge_ids=self.graph.edge_ids[start:end],
            lengths_m=self.graph.lengths_m[start:end],
        )

    def location(self, node: int) -> LatLon:
        return self.graph.location(node)

    def edge_source(self, edge_id: int) -> int:
        return int(self.graph.edge_sources[edge_id])

    def describe_edge(self, edge_id: int) -> EdgeInfo:
        segment_index = int(self.graph.segment_ids[edge_id])
        length = float(self.graph.lengths_m[edge_id])
        if bool(self.graph.reversed[edge_id]):
            start, end = length, 0.0
        else:
            start, end = 0.0, length
        return EdgeInfo(
            segment_index=segment_index,
            start_m=start,
            end_m=end,
            length_m=length,
            duration_s=float(self.weights[edge_id]),
        )
