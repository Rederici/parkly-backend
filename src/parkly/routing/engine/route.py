from datetime import timedelta

from parkly.routing.exceptions import GeometryBuildError
from parkly.routing.types import LatLon, Route

from .pathfinding import SearchResult
from .virtual import VirtualGraph


class RouteBuilder:
    def build(
        self,
        graph: VirtualGraph,
        result: SearchResult,
        target: int,
        *,
        start: LatLon,
        end: LatLon,
    ) -> Route:
        points: list[LatLon] = []
        distance_m = 0.0
        duration_s = 0.0

        for edge_id in result.path_edges(target):
            try:
                info = graph.describe_edge(edge_id)
                polyline = graph.base.geometry.slice(info.segment_index, info.start_m, info.end_m)
            except (IndexError, ValueError) as exc:
                raise GeometryBuildError(f"Не удалось построить геометрию ребра {edge_id}") from exc
            _extend(points, polyline)
            distance_m += info.length_m
            duration_s += info.duration_s

        if not points:
            points = [start, end] if start != end else [start, start]
        elif len(points) == 1:
            points.append(points[0])

        return Route(
            duration=timedelta(seconds=duration_s),
            distance_m=distance_m,
            geometry=tuple(points),
        )


def _extend(points: list[LatLon], polyline: tuple[LatLon, ...]) -> None:
    for point in polyline:
        if not points or points[-1] != point:
            points.append(point)
