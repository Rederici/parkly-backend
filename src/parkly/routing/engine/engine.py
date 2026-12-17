"""Публичная реализация :class:`parkly.routing.ports.RouteMatrixEngine`.

`LocalRoutingEngine` связывает граф, пространственный индекс, привязку координат,
алгоритмы поиска и построители результатов. Тяжёлые операции выполняются в отдельном потоке.
"""

import asyncio
from collections.abc import Sequence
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
from parkly.routing.types import EngineStatus, LatLon, Matrix, Route, TravelMode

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
    """Локальный движок маршрутизации поверх собственного графа.

    Движок реализует протокол :class:`RouteMatrixEngine` и объединяет:

    - CSR-граф дорожной сети;
    - R-tree для поиска ближайших сегментов;
    - привязку координат и виртуальные вершины;
    - Dijkstra и A*;
    - построение маршрутов и матриц.

    Граф и пространственный индекс создаются один раз и переиспользуются между
    запросами. Публичные методы асинхронные и выполняют тяжёлые вычисления
    через :func:`asyncio.to_thread`.

    Examples:
        >>> engine = LocalRoutingEngine.from_osm_xml("moscow.osm")
        >>> route = await engine.route(
        ...     LatLon(55.7539, 37.6208),
        ...     LatLon(55.7312, 37.6020),
        ...     TravelMode.DRIVING,
        ... )
        >>> route.distance_m > 0
        True
    """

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
        """Создаёт движок из готовых компонентов.

        Обычно используется :meth:`from_network` или :meth:`from_osm_xml`.
        Конструктор также позволяет создать движок без графа или без индекса,
        чтобы :meth:`status` мог сообщить о неполной инициализации.

        Args:
            graph: Готовый CSR-граф или `None`.
            spatial_index: Пространственный индекс сегментов или `None`.
            profiles: Профили режимов передвижения.
            config: Настройки движка.
            weights: Необязательный провайдер динамических весов.
            errors: Ошибки инициализации для отображения в статусе.
        """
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
        """Создаёт движок из нейтрального описания сети.

        Args:
            network: Дорожная сеть.
            profiles: Профили режимов передвижения.
            config: Настройки движка.
            weights: Необязательный провайдер динамических весов.

        Returns:
            Полностью инициализированный движок с графом и R-tree.
        """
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
        """Создаёт движок из OSM XML.

        Args:
            path: Путь к `.osm` файлу.
            profiles: Профили режимов передвижения.
            config: Настройки движка.
            weights: Необязательный провайдер динамических весов.

        Returns:
            Движок с графом, построенным из OSM.

        Examples:
            >>> engine = LocalRoutingEngine.from_osm_xml("map.osm")
        """
        return cls.from_network(load_osm_xml(path), profiles=profiles, config=config, weights=weights)

    @classmethod
    def failed(
        cls,
        error: str,
        *,
        profiles: TravelProfiles = DEFAULT_PROFILES,
        config: RoutingConfig | None = None,
    ) -> Self:
        """Создаёт движок в состоянии ошибки инициализации.

        Такой движок не умеет строить маршруты, но :meth:`status` возвращает
        причину ошибки и признаки загруженности компонентов.

        Args:
            error: Текст ошибки.
            profiles: Профили режимов.
            config: Настройки движка.

        Returns:
            Движок без графа и пространственного индекса.
        """
        return cls(None, None, profiles=profiles, config=config, errors=(error,))

    async def route(
        self,
        origin: LatLon,
        destination: LatLon,
        mode: TravelMode,
    ) -> Route:
        """Строит маршрут между двумя координатами.

        Координаты привязываются к реальной геометрии дорог, после чего A*
        (или Dijkstra по настройке) ищет путь по виртуальному графу.

        Args:
            origin: Начальная точка.
            destination: Конечная точка.
            mode: Режим передвижения.

        Returns:
            Доменный маршрут с геометрией, временем и расстоянием.

        Raises:
            InvalidLocation: Если переданы не координаты `LatLon`.
            UnsupportedTravelMode: Если режим не поддерживается.
            GraphNotLoaded: Если граф не загружен.
            SpatialIndexUnavailable: Если пространственный индекс недоступен.
            SnapFailed: Если точку не удалось привязать к дороге.
            NoRouteFound: Если путь между точками не существует.
        """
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
        """Строит матрицу времени и расстояний.

        Для каждого источника выполняется один Dijkstra; результаты сразу
        собираются для всех целей.

        Args:
            sources: Начальные точки.
            targets: Конечные точки.
            mode: Режим передвижения.

        Returns:
            Матрица `sources × targets`; недостижимые пары имеют значение `None`.

        Raises:
            ValueError: Если `sources` или `targets` пусты.
            InvalidLocation: Если переданы не координаты `LatLon`.
            UnsupportedTravelMode: Если режим не поддерживается.
            GraphNotLoaded: Если граф не загружен.
            SpatialIndexUnavailable: Если индекс недоступен.
            SnapFailed: Если хотя бы одну точку не удалось привязать.
        """
        if not sources or not targets:
            raise ValueError("sources и targets не должны быть пустыми")
        for point in (*sources, *targets):
            _require_location(point)
        self._require_mode(mode)
        self._require_ready()
        return await asyncio.to_thread(self._matrix_sync, sources, targets, mode)

    async def status(self) -> EngineStatus:
        """Возвращает состояние движка без тяжёлых операций.

        Returns:
            :class:`EngineStatus` с признаками инициализации, размерами графа
            и списком ошибок загрузки.
        """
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
        """Синхронная реализация :meth:`route`.

        Args:
            origin: Начальная точка.
            destination: Конечная точка.
            mode: Режим передвижения.

        Returns:
            Построенный маршрут.

        Raises:
            SnapFailed: Если точки не привязались.
            NoRouteFound: Если путь не найден.
        """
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
        """Синхронная реализация :meth:`matrix`.

        Args:
            sources: Начальные точки.
            targets: Конечные точки.
            mode: Режим передвижения.

        Returns:
            Матрица стоимостей.
        """
        builder = MatrixBuilder(self._require_graph(), self._require_resolver(), self._config)
        return builder.build(sources, targets, mode, view=self._view(mode))

    def _require_ready(self) -> None:
        """Проверяет, что граф и индекс загружены.

        Raises:
            GraphNotLoaded: Если граф отсутствует.
            SpatialIndexUnavailable: Если индекс отсутствует.
        """
        if self._graph is None:
            raise GraphNotLoaded()
        if self._spatial_index is None or self._resolver is None:
            raise SpatialIndexUnavailable()

    def _require_graph(self) -> CsrGraph:
        """Возвращает граф или поднимает ошибку.

        Returns:
            Загруженный CSR-граф.

        Raises:
            GraphNotLoaded: Если граф отсутствует.
        """
        if self._graph is None:
            raise GraphNotLoaded()
        return self._graph

    def _require_resolver(self) -> GraphResolver:
        """Возвращает резолвер или поднимает ошибку.

        Returns:
            Инициализированный :class:`GraphResolver`.

        Raises:
            SpatialIndexUnavailable: Если индекс отсутствует.
        """
        if self._resolver is None:
            raise SpatialIndexUnavailable()
        return self._resolver

    def _require_mode(self, mode: TravelMode) -> None:
        """Проверяет поддержку режима передвижения.

        Args:
            mode: Режим передвижения.

        Raises:
            UnsupportedTravelMode: Если режим отсутствует в профилях или графе.
        """
        self._profiles.get(mode)
        graph = self._graph
        if graph is not None and mode not in graph.weights:
            raise UnsupportedTravelMode(f"Режим {mode!r} не поддерживается графом")

    def _view(self, mode: TravelMode) -> CsrView:
        """Создаёт представление графа с актуальными весами.

        Args:
            mode: Режим передвижения.

        Returns:
            :class:`CsrView` с базовыми или динамическими весами.
        """
        graph = self._require_graph()
        if self._weights is None:
            return graph.view(mode)
        return graph.view(mode, weights=self._weights(graph, mode))


def _require_location(point: object) -> None:
    """Проверяет, что аргумент является координатами `LatLon`.

    Args:
        point: Проверяемое значение.

    Raises:
        InvalidLocation: Если значение не является `LatLon`.
    """
    if not isinstance(point, LatLon):
        raise InvalidLocation("Ожидались координаты LatLon")


@cache
def _package_version() -> str | None:
    """Возвращает версию установленного пакета `parkly`.

    Returns:
        Строка версии или `None`, если метаданные пакета недоступны.
    """
    try:
        return version("parkly")
    except PackageNotFoundError:
        return None
