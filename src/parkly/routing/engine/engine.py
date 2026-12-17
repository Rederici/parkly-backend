import asyncio
from collections.abc import Sequence
from datetime import timedelta
from functools import cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Self

from parkly.routing.exceptions import (
    GraphNotLoaded,
    InvalidLocation,
    NoRouteFound,
    SpatialIndexUnavailable,
    UnsupportedTravelMode,
)
from parkly.routing.types import EngineStatus, LatLon, Matrix, Route, TravelCost, TravelMode

from .builder import build_graph
from .config import RoutingConfig, SearchAlgorithm
from .csr import CsrGraph, CsrView
from .matrix import MatrixBuilder
from .osm import load_osm_xml
from .pathfinding import a_star, dijkstra
from .profiles import DEFAULT_PROFILES, TravelProfiles
from .resolver import GraphResolver
from .route import RouteBuilder
from .source import RoadNetwork
from .spatial import RTreeSpatialIndex, SpatialIndex
from .virtual import VirtualGraphBuilder
from .weights import EdgeWeights


class LocalRoutingEngine:
    def __init__(
        self,
        graph: CsrGraph | None = None,
        spatial_index: SpatialIndex | None = None,
        *,
        profiles: TravelProfiles = DEFAULT_PROFILES,
        config: RoutingConfig | None = None,
        weights: EdgeWeights | None = None,
        errors: Sequence[str] = (),
    ) -> None:
        self._graph = graph
        self._spatial_index = spatial_index
        self._profiles = profiles
        self._config = config or RoutingConfig()
        self._weights = weights
        self._errors = tuple(errors)
        self._resolver = (
            GraphResolver(
                graph,
                spatial_index,
                search_radius_m=self._config.search_radius_m,
                max_snap_distance_m=self._config.max_snap_distance_m,
            )
            if graph is not None and spatial_index is not None
            else None
        )

    @classmethod
    def from_network(
        cls,
        network: RoadNetwork,
        *,
        profiles: TravelProfiles = DEFAULT_PROFILES,
        config: RoutingConfig | None = None,
        weights: EdgeWeights | None = None,
    ) -> Self:
        graph = build_graph(network, profiles)
        return cls(
            graph,
            RTreeSpatialIndex(graph.geometry),
            profiles=profiles,
            config=config,
            weights=weights,
        )

    @classmethod
    def from_osm_xml(
        cls,
        path: str | Path,
        *,
        profiles: TravelProfiles = DEFAULT_PROFILES,
        config: RoutingConfig | None = None,
        weights: EdgeWeights | None = None,
    ) -> Self:
        return cls.from_network(load_osm_xml(path), profiles=profiles, config=config, weights=weights)

    @classmethod
    def failed(
        cls,
        error: str,
        *,
        profiles: TravelProfiles = DEFAULT_PROFILES,
        config: RoutingConfig | None = None,
    ) -> Self:
        return cls(None, None, profiles=profiles, config=config, errors=(error,))

    async def route(
        self,
        origin: LatLon,
        destination: LatLon,
        mode: TravelMode,
    ) -> Route:
        _require_location(origin)
        _require_location(destination)
        self._require_mode(mode)
        self._require_ready()
        return await asyncio.to_thread(self._route_sync, origin, destination, mode)

    async def matrix(
        self,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        mode: TravelMode,
    ) -> Matrix:
        if not sources or not targets:
            raise ValueError("sources и targets не должны быть пустыми")
        for point in (*sources, *targets):
            _require_location(point)
        self._require_mode(mode)
        self._require_ready()
        return await asyncio.to_thread(self._matrix_sync, sources, targets, mode)

    async def within(
        self,
        center: LatLon,
        points: Sequence[LatLon],
        limit: timedelta,
        mode: TravelMode,
    ) -> dict[LatLon, TravelCost]:
        """Какие из точек лежат не дальше limit от center и сколько до них идти.

        Это ограниченный проход Дейкстры: поиск расходится от center и останавливается,
        когда время превысило limit. Дальние улицы не просматриваются. Метод выбран в PR-97.
        """
        _require_location(center)
        self._require_mode(mode)
        self._require_ready()
        return await asyncio.to_thread(self._within_sync, center, points, limit, mode)

    async def status(self) -> EngineStatus:
        graph = self._graph
        initialized = graph is not None and self._spatial_index is not None
        node_count = graph.node_count if graph is not None else None
        edge_count = graph.edge_count if graph is not None else None
        raw: dict[str, object] = {
            "initialized": initialized,
            "graph_loaded": graph is not None,
            "spatial_index_ready": self._spatial_index is not None,
            "node_count": node_count,
            "edge_count": edge_count,
            "errors": list(self._errors),
        }
        return EngineStatus(
            version=_package_version(),
            tileset_last_modified=None,
            raw=raw,
            initialized=initialized,
            graph_loaded=graph is not None,
            spatial_index_ready=self._spatial_index is not None,
            node_count=node_count,
            edge_count=edge_count,
            errors=self._errors,
        )

    def _route_sync(self, origin: LatLon, destination: LatLon, mode: TravelMode) -> Route:
        resolver = self._require_resolver()
        view = self._view(mode)
        origin_snap = resolver.resolve(origin, mode)
        destination_snap = resolver.resolve(destination, mode)

        builder = VirtualGraphBuilder(view)
        source = builder.add(origin_snap)
        target = builder.add(destination_snap)
        virtual = builder.build()

        if self._config.route_algorithm == SearchAlgorithm.A_STAR:
            result = a_star(virtual, source, target)
        else:
            result = dijkstra(virtual, source, targets={target})

        if not result.reached(target):
            raise NoRouteFound(f"Нет маршрута из ({origin.lat}, {origin.lon}) в ({destination.lat}, {destination.lon})")
        return RouteBuilder().build(
            virtual,
            result,
            target,
            start=origin_snap.location,
            end=destination_snap.location,
        )

    def _matrix_sync(
        self,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        mode: TravelMode,
    ) -> Matrix:
        builder = MatrixBuilder(self._require_graph(), self._require_resolver(), self._config)
        return builder.build(sources, targets, mode, view=self._view(mode))

    def _within_sync(
        self, center: LatLon, points: Sequence[LatLon], limit: timedelta, mode: TravelMode
    ) -> dict[LatLon, TravelCost]:
        resolver = self._require_resolver()
        builder = VirtualGraphBuilder(self._view(mode))
        source = builder.add(resolver.resolve(center, mode))
        nodes = {point: builder.add(resolver.resolve(point, mode)) for point in points}

        found = dijkstra(builder.build(), source, max_cost=limit.total_seconds())
        return {
            point: TravelCost(
                duration=timedelta(seconds=float(found.costs[node])),
                distance_m=float(found.distances[node]),
            )
            for point, node in nodes.items()
            if found.reached(node)
        }

    def _require_ready(self) -> None:
        if self._graph is None:
            raise GraphNotLoaded()
        if self._spatial_index is None or self._resolver is None:
            raise SpatialIndexUnavailable()

    def _require_graph(self) -> CsrGraph:
        if self._graph is None:
            raise GraphNotLoaded()
        return self._graph

    def _require_resolver(self) -> GraphResolver:
        if self._resolver is None:
            raise SpatialIndexUnavailable()
        return self._resolver

    def _require_mode(self, mode: TravelMode) -> None:
        self._profiles.get(mode)
        graph = self._graph
        if graph is not None and mode not in graph.weights:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом")

    def _view(self, mode: TravelMode) -> CsrView:
        graph = self._require_graph()
        if self._weights is None:
            return graph.view(mode)
        return graph.view(mode, weights=self._weights(graph, mode))


def _require_location(point: object) -> None:
    if not isinstance(point, LatLon):
        raise InvalidLocation("Ожидались координаты LatLon")


@cache
def _package_version() -> str | None:
    try:
        return version("parkly")
    except PackageNotFoundError:
        return None
