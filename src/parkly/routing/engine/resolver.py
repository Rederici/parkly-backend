import math
from dataclasses import dataclass

from parkly.routing.exceptions import SnapFailed
from parkly.routing.types import LatLon, TravelMode

from .csr import CsrGraph
from .spatial import SpatialIndex


@dataclass(frozen=True, slots=True)
class Snap:
    segment_index: int
    position_m: float
    length_m: float
    location: LatLon
    snap_distance_m: float
    forward_edge_id: int | None
    backward_edge_id: int | None

    @property
    def fraction(self) -> float:
        if self.length_m == 0.0:
            return 0.0
        return self.position_m / self.length_m


class GraphResolver:
    def __init__(
        self,
        graph: CsrGraph,
        spatial_index: SpatialIndex,
        *,
        search_radius_m: float = 1_000.0,
        max_snap_distance_m: float = 500.0,
    ) -> None:
        self._graph = graph
        self._index = spatial_index
        self._search_radius_m = max(search_radius_m, max_snap_distance_m)
        self._max_snap_distance_m = max_snap_distance_m

    def resolve(self, point: LatLon, mode: TravelMode) -> Snap:
        snap = self.try_resolve(point, mode)
        if snap is None:
            raise SnapFailed(f"Не удалось привязать точку ({point.lat}, {point.lon}) к дорожной сети")
        return snap

    def try_resolve(self, point: LatLon, mode: TravelMode) -> Snap | None:
        best: Snap | None = None
        for segment_index in self._index.candidates(point, radius_m=self._search_radius_m):
            candidate = self._evaluate(int(segment_index), point, mode)
            if candidate is None:
                continue
            if candidate.snap_distance_m > self._max_snap_distance_m:
                continue
            if best is None or candidate.snap_distance_m < best.snap_distance_m:
                best = candidate
        return best

    def _evaluate(self, segment_index: int, point: LatLon, mode: TravelMode) -> Snap | None:
        forward_edge: int | None = None
        backward_edge: int | None = None
        for edge_id in self._graph.segment_edges(segment_index):
            if not math.isfinite(self._graph.edge_weight(edge_id, mode)):
                continue
            if bool(self._graph.reversed[edge_id]):
                backward_edge = edge_id
            else:
                forward_edge = edge_id

        if forward_edge is None and backward_edge is None:
            return None

        projection = self._graph.geometry.project(segment_index, point)
        return Snap(
            segment_index=segment_index,
            position_m=projection.position_m,
            length_m=self._graph.geometry.length_m(segment_index),
            location=projection.location,
            snap_distance_m=projection.distance_m,
            forward_edge_id=forward_edge,
            backward_edge_id=backward_edge,
        )
