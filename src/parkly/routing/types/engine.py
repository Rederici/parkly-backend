"""Доменные типы Routing Engine.

Модуль содержит общие модели, которые используют и адаптер Valhalla, и локальный движок.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Self

from .geometry import Area, LatLon, Polyline

__all__ = [
    "EngineStatus",
    "Isochrone",
    "Matrix",
    "Route",
    "TravelCost",
    "TravelMode",
]


class TravelMode(StrEnum):
    DRIVING = "driving"
    WALKING = "walking"


@dataclass(frozen=True, slots=True)
class Route:
    duration: timedelta
    distance_m: float
    geometry: Polyline

    def __post_init__(self) -> None:
        if len(self.geometry) < 2:
            raise ValueError("Route требует минимум 2 вершины")

    @property
    def start(self) -> LatLon:
        return self.geometry[0]

    @property
    def end(self) -> LatLon:
        return self.geometry[-1]


@dataclass(frozen=True, slots=True)
class Isochrone:
    duration: timedelta
    area: Area


@dataclass(frozen=True, slots=True)
class TravelCost:
    duration: timedelta
    distance_m: float


@dataclass(frozen=True, slots=True)
class Matrix:
    sources: tuple[LatLon, ...]
    targets: tuple[LatLon, ...]
    costs: Mapping[tuple[LatLon, LatLon], TravelCost | None]

    @classmethod
    def from_table(
        cls,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        table: Sequence[Sequence[TravelCost | None]],
    ) -> Self:
        costs = {
            (source, target): cost
            for source, row in zip(sources, table, strict=True)
            for target, cost in zip(targets, row, strict=True)
        }
        return cls(
            tuple(sources),
            tuple(targets),
            MappingProxyType(costs),
        )

    def cost(self, source: LatLon, target: LatLon) -> TravelCost | None:
        self._require_source(source)
        self._require_target(target)
        return self.costs[source, target]

    def costs_from(self, source: LatLon) -> Mapping[LatLon, TravelCost | None]:
        self._require_source(source)
        return {target: self.costs[source, target] for target in self.targets}

    def costs_to(self, target: LatLon) -> Mapping[LatLon, TravelCost | None]:
        self._require_target(target)
        return {source: self.costs[source, target] for source in self.sources}

    def _require_source(self, source: LatLon) -> None:
        if source not in self.sources:
            raise KeyError(f"{source} не является источником этой матрицы")

    def _require_target(self, target: LatLon) -> None:
        if target not in self.targets:
            raise KeyError(f"{target} не является целью этой матрицы")


@dataclass(frozen=True, slots=True)
class EngineStatus:
    """Состояние движка маршрутизации.

    Поля `version`, `tileset_last_modified` и `raw` сохранены для
    совместимости с HTTP-адаптером Valhalla. Локальный движок заполняет
    также явные признаки инициализации и размеры графа.

    Attributes:
        version: Версия движка или `None`.
        tileset_last_modified: Время изменения тайлов для Valhalla или `None`.
        raw: Исходный ответ/снимок состояния движка.
        initialized: Полностью ли инициализирован движок.
        graph_loaded: Загружен ли дорожный граф.
        spatial_index_ready: Доступен ли пространственный индекс.
        node_count: Количество вершин графа.
        edge_count: Количество направленных рёбер.
        errors: Ошибки инициализации или загрузки.
    """

    version: str | None
    tileset_last_modified: int | None
    raw: dict[str, object]
    initialized: bool | None = None
    graph_loaded: bool | None = None
    spatial_index_ready: bool | None = None
    node_count: int | None = None
    edge_count: int | None = None
    errors: tuple[str, ...] = ()
