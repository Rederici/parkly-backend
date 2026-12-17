"""Конфигурация локального Routing Engine.

Здесь задаются алгоритмы поиска, радиусы привязки координат.
"""

from dataclasses import dataclass
from enum import StrEnum


class SearchAlgorithm(StrEnum):
    """Алгоритмы поиска кратчайшего пути.

    Attributes:
        DIJKSTRA: Поиск от источника до одной или нескольких целей.
        A_STAR: Поиск до одной цели с географической эвристикой.
    """

    DIJKSTRA = "dijkstra"
    A_STAR = "a_star"


@dataclass(frozen=True, slots=True)
class RoutingConfig:
    """Настройки локального Routing Engine.

    Attributes:
        route_algorithm: Алгоритм для :meth:`LocalRoutingEngine.route`.
            По умолчанию A*.
        matrix_algorithm: Алгоритм для матриц. Поддерживается только Dijkstra,
            потому что один поиск должен обслуживать все цели.
        search_radius_m: Радиус поиска кандидатов R-tree в метрах.
        max_snap_distance_m: Максимально допустимое расстояние от точки до дороги.

    Examples:
        >>> config = RoutingConfig(route_algorithm=SearchAlgorithm.DIJKSTRA)
        >>> config.route_algorithm
        <SearchAlgorithm.DIJKSTRA: 'dijkstra'>
    """

    route_algorithm: SearchAlgorithm = SearchAlgorithm.A_STAR
    matrix_algorithm: SearchAlgorithm = SearchAlgorithm.DIJKSTRA
    search_radius_m: float = 1_000.0
    max_snap_distance_m: float = 500.0

    def __post_init__(self) -> None:
        """Проверяет корректность настроек.

        Raises:
            ValueError: Если радиусы отрицательные, буфер отрицательный или для
                матрицы выбран неподдерживаемый алгоритм.
        """
        if self.search_radius_m <= 0.0:
            raise ValueError("search_radius_m должен быть положительным")
        if self.max_snap_distance_m <= 0.0:
            raise ValueError("max_snap_distance_m должен быть положительным")
        if not isinstance(self.route_algorithm, SearchAlgorithm):
            raise ValueError(f"Неизвестный алгоритм маршрута: {self.route_algorithm!r}")
        if self.matrix_algorithm != SearchAlgorithm.DIJKSTRA:
            raise ValueError("matrix поддерживает только Dijkstra")
