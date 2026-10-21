"""Адаптер Valhalla: реализация RoutingEngine поверх HTTP API.

Всё, что специфично для Valhalla, живёт здесь и не выходит за пределы модуля:
формат запросов и ответов, costing, polyline6, километры, минуты, коды ошибок.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import Any, Self

import geojson_pydantic as gj
import httpx
from pydantic import BaseModel

from parkly.routing.exceptions import EngineUnavailable, NoRouteFound, RoutingError
from parkly.routing.types import (
    Area,
    EngineStatus,
    Isochrone,
    LatLon,
    Matrix,
    Route,
    TravelCost,
    TravelMode,
)

from .geojson import AreaGeometry
from .polyline import decode_polyline6

_COSTING: dict[TravelMode, str] = {
    TravelMode.DRIVING: "auto",
    TravelMode.WALKING: "pedestrian",
}

_NO_PATH_ERROR_CODE = 442


def _point(p: LatLon) -> dict[str, float]:
    return {"lat": p.lat, "lon": p.lon}


def _parse_route(data: dict[str, Any]) -> Route:
    trip = data["trip"]
    geometry = tuple(
        point for leg in trip["legs"] for point in decode_polyline6(leg["shape"])
    )
    summary = trip["summary"]
    return Route(
        duration=timedelta(seconds=float(summary["time"])),
        distance_m=float(summary["length"]) * 1000.0,
        geometry=geometry,
    )


def _travel_cost(cell: dict[str, Any]) -> TravelCost | None:
    if cell.get("time") is None or cell.get("distance") is None:
        return None
    return TravelCost(
        duration=timedelta(seconds=float(cell["time"])),
        distance_m=float(cell["distance"]) * 1000.0,
    )


def _parse_matrix(
    data: dict[str, Any],
    sources: Sequence[LatLon],
    targets: Sequence[LatLon],
) -> Matrix:
    table = [[_travel_cost(cell) for cell in row] for row in data["sources_to_targets"]]
    return Matrix.from_table(sources, targets, table)


class _ContourProperties(BaseModel):
    contour: float


_ContourCollection = gj.FeatureCollection[gj.Feature[AreaGeometry, _ContourProperties]]


def _parse_isochrones(data: dict[str, Any]) -> list[Isochrone]:
    result: list[Isochrone] = []
    for feature in _ContourCollection.model_validate(data).features:
        if feature.geometry is None or feature.properties is None:
            raise RoutingError("Контур изохроны без геометрии или свойств")
        result.append(
            Isochrone(
                duration=timedelta(minutes=feature.properties.contour),
                area=Area(feature.geometry.to_polygons()),
            )
        )
    result.sort(key=lambda iso: iso.duration)
    return result


def _parse_status(data: dict[str, Any]) -> EngineStatus:
    return EngineStatus(
        version=data.get("version"),
        tileset_last_modified=data.get("tileset_last_modified"),
        raw=data,
    )


def _guarded[T](parse: Callable[..., T], *args: Any) -> T:
    """Разбор ответа движка: любая неожиданность превращается в RoutingError."""
    try:
        return parse(*args)
    except RoutingError:
        raise
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RoutingError(f"Неожиданный ответ движка: {exc!r}") from exc


class ValhallaHttpClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._owns_client = client is None
        self._http = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def route(
        self,
        origin: LatLon,
        destination: LatLon,
        mode: TravelMode,
    ) -> Route:
        data = await self._request(
            "POST",
            "/route",
            json={
                "locations": [_point(origin), _point(destination)],
                "costing": _COSTING[mode],
                "directions_type": "none",
            },
        )
        return _guarded(_parse_route, data)

    async def matrix(
        self,
        sources: Sequence[LatLon],
        targets: Sequence[LatLon],
        mode: TravelMode,
    ) -> Matrix:
        if not sources or not targets:
            raise ValueError("sources и targets не должны быть пустыми")
        data = await self._request(
            "POST",
            "/sources_to_targets",
            json={
                "sources": [_point(p) for p in sources],
                "targets": [_point(p) for p in targets],
                "costing": _COSTING[mode],
            },
        )
        return _guarded(_parse_matrix, data, sources, targets)

    async def isochrone(
        self,
        origin: LatLon,
        durations: Sequence[timedelta],
        mode: TravelMode,
    ) -> list[Isochrone]:
        if not durations:
            raise ValueError("durations не должен быть пустым")
        data = await self._request(
            "POST",
            "/isochrone",
            json={
                "locations": [_point(origin)],
                "costing": _COSTING[mode],
                "contours": [{"time": d / timedelta(minutes=1)} for d in durations],
                "polygons": True,
            },
        )
        return _guarded(_parse_isochrones, data)

    async def status(self) -> EngineStatus:
        return _guarded(_parse_status, await self._request("GET", "/status"))

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = await self._http.request(method, path, json=json)
        except httpx.HTTPError as exc:
            raise EngineUnavailable(f"Движок недоступен: {exc!r}") from exc

        if response.status_code >= 500:
            raise EngineUnavailable(
                f"Движок вернул {response.status_code}: {response.text[:200]}"
            )
        if response.status_code >= 400:
            self._raise_client_error(response)
        return response.json()

    @staticmethod
    def _raise_client_error(response: httpx.Response) -> None:
        try:
            body = response.json()
            code = body.get("error_code")
            message = body.get("error", response.text)
        except ValueError:
            code, message = None, response.text
        if code == _NO_PATH_ERROR_CODE:
            raise NoRouteFound(message)
        raise RoutingError(f"Запрос отклонён ({response.status_code}): {message}")
