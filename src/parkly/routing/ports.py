from collections.abc import Sequence
from datetime import timedelta
from typing import Protocol, runtime_checkable

from parkly.routing.types import EngineStatus, Isochrone, LatLon, Matrix, Route
from parkly.routing.types.engine import TravelMode


@runtime_checkable
class RouteMatrixEngine(Protocol):
    """Общий интерфейс движков маршрутизации и матриц."""

    async def route(
        self,
        origin: LatLon,
        destination: LatLon,
        mode: TravelMode,
    ) -> Route:
        """Маршрут от origin до destination."""
        ...

    async def matrix(
        self,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        mode: TravelMode,
    ) -> Matrix:
        """Время и длины путей для всех пар (sources × targets)."""
        ...

    async def status(self) -> EngineStatus:
        """Состояние движка."""
        ...


@runtime_checkable
class RoutingEngine(RouteMatrixEngine, Protocol):
    """Интерфейс движка с поддержкой изохрон."""

    async def isochrone(
        self,
        origin: LatLon,
        durations: Sequence[timedelta],
        mode: TravelMode,
    ) -> list[Isochrone]:
        """Зоны достижимости из origin, по одной на длительность; по возрастанию."""
        ...
