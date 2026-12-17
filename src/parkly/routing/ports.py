from collections.abc import Sequence
from datetime import timedelta
from typing import Protocol, runtime_checkable

from parkly.routing.types import EngineStatus, Isochrone, LatLon, Matrix, Route, TravelCost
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
class NearbyEngine(RouteMatrixEngine, Protocol):
    """Движок, который умеет отбирать точки по времени в пути."""

    async def within(
        self,
        center: LatLon,
        points: Sequence[LatLon],
        limit: timedelta,
        mode: TravelMode,
    ) -> dict[LatLon, TravelCost]:
        """Точки не дальше limit от center и время до каждой."""
        ...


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
