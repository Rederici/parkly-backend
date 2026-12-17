from dataclasses import dataclass
from enum import StrEnum


class SearchAlgorithm(StrEnum):
    DIJKSTRA = "dijkstra"
    A_STAR = "a_star"


@dataclass(frozen=True, slots=True)
class RoutingConfig:
    route_algorithm: SearchAlgorithm = SearchAlgorithm.A_STAR
    matrix_algorithm: SearchAlgorithm = SearchAlgorithm.DIJKSTRA
    search_radius_m: float = 1_000.0
    max_snap_distance_m: float = 500.0

    def __post_init__(self) -> None:
        if self.search_radius_m <= 0.0:
            raise ValueError("search_radius_m должен быть положительным")
        if self.max_snap_distance_m <= 0.0:
            raise ValueError("max_snap_distance_m должен быть положительным")
        if not isinstance(self.route_algorithm, SearchAlgorithm):
            raise ValueError(f"Неизвестный алгоритм маршрута: {self.route_algorithm!r}")
        if self.matrix_algorithm != SearchAlgorithm.DIJKSTRA:
            raise ValueError("matrix поддерживает только Dijkstra")
