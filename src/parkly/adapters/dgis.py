from typing import Any
import httpx
from fastapi import HTTPException, status

from parkly.config import config
from parkly.schemas.geo import (
    Point,
    SuggestItem,
    SuggestResponse,
    GeocodeItem,
    GeocodeResponse,
)
from parkly.utils.logger import logger


class DgisAdapter:
    """
    Адаптер к сервисам 2GIS (Geosuggest и Geocoder).
    Централизованно управляет расходом API-лимитов, ограничением регионом (Москва)
    и нормализацией внешних ответов в единую структуру Parkly.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        default_region_id: int | None = None,
        timeout: float | None = None,
    ):
        self._base_url = base_url
        self._api_key = api_key
        self._default_region_id = default_region_id
        self._timeout = timeout

    @property
    def base_url(self) -> str:
        return (self._base_url or config.dgis_api_base_url).rstrip("/")

    @property
    def api_key(self) -> str:
        return self._api_key if self._api_key is not None else config.dgis_api_key

    @property
    def default_region_id(self) -> int:
        return (
            self._default_region_id
            if self._default_region_id is not None
            else config.dgis_default_region_id
        )

    @property
    def timeout(self) -> float:
        return (
            self._timeout
            if self._timeout is not None
            else config.dgis_timeout_seconds
        )

    def _ensure_api_key(self) -> None:
        if not self.api_key:
            logger.error("2GIS API key is not configured in settings")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="2GIS API key is not configured on server",
            )

    async def suggest(
        self,
        query: str,
        region_id: int | None = None,
        limit: int = 10,
        suggest_type: str | None = "address",
    ) -> SuggestResponse:
        """
        Получение поисковых подсказок (autocomplete) адресов с координатами.
        Ограничивается Москвой (region_id=32 по умолчанию).
        """
        q = query.strip()
        if not q:
            return SuggestResponse(items=[], total=0)

        self._ensure_api_key()

        params: dict[str, Any] = {
            "q": q,
            "key": self.api_key,
            "region_id": region_id or self.default_region_id,
            "fields": "items.point,items.address",
            "page_size": min(max(1, limit), 50),
            "locale": "ru_RU",
        }
        if suggest_type:
            params["suggest_type"] = suggest_type

        url = f"{self.base_url}/3.0/suggests"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            logger.error(f"2GIS suggest timeout for query '{q}': {exc}")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="2GIS service timeout during suggest request",
            ) from exc
        except httpx.RequestError as exc:
            logger.error(f"2GIS suggest network error for query '{q}': {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Network error communicating with 2GIS API",
            ) from exc

        if response.status_code == status.HTTP_404_NOT_FOUND:
            return SuggestResponse(items=[], total=0)

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            logger.error(f"2GIS auth failed: status {response.status_code}, body: {response.text}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API authorization failure",
            )

        if response.is_server_error:
            logger.error(f"2GIS server error: status {response.status_code}, body: {response.text}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API server error",
            )

        if response.is_error:
            logger.warning(f"2GIS suggest client error {response.status_code}: {response.text}")
            return SuggestResponse(items=[], total=0)

        data = response.json()
        result = data.get("result", {})
        raw_items = result.get("items", [])

        items: list[SuggestItem] = []
        for raw in raw_items:
            point: Point | None = None
            raw_point = raw.get("point")
            if isinstance(raw_point, dict) and "lat" in raw_point and "lon" in raw_point:
                point = Point(lat=float(raw_point["lat"]), lon=float(raw_point["lon"]))

            title = raw.get("name") or raw.get("suggested_text") or ""
            subtitle = raw.get("full_name") or raw.get("address_name")
            full_address = raw.get("full_name") or raw.get("address_name") or title

            items.append(
                SuggestItem(
                    id=str(raw["id"]) if raw.get("id") is not None else None,
                    title=title,
                    subtitle=subtitle,
                    full_address=full_address,
                    type=raw.get("type"),
                    point=point,
                )
            )

        return SuggestResponse(items=items, total=len(items))

    async def geocode(
        self,
        query: str,
        region_id: int | None = None,
        limit: int = 10,
    ) -> GeocodeResponse:
        """
        Прямое геокодирование: преобразование текстового адреса в координаты.
        Ограничивается Москвой (region_id=32 по умолчанию).
        """
        q = query.strip()
        if not q:
            return GeocodeResponse(items=[], total=0)

        self._ensure_api_key()

        params: dict[str, Any] = {
            "q": q,
            "key": self.api_key,
            "region_id": region_id or self.default_region_id,
            "fields": "items.point,items.address,items.geometry.centroid",
            "page_size": min(max(1, limit), 50),
            "locale": "ru_RU",
        }

        url = f"{self.base_url}/3.0/items/geocode"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            logger.error(f"2GIS geocode timeout for query '{q}': {exc}")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="2GIS service timeout during geocode request",
            ) from exc
        except httpx.RequestError as exc:
            logger.error(f"2GIS geocode network error for query '{q}': {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Network error communicating with 2GIS API",
            ) from exc

        if response.status_code == status.HTTP_404_NOT_FOUND:
            return GeocodeResponse(items=[], total=0)

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            logger.error(f"2GIS auth failed: status {response.status_code}, body: {response.text}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API authorization failure",
            )

        if response.is_server_error:
            logger.error(f"2GIS server error: status {response.status_code}, body: {response.text}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API server error",
            )

        if response.is_error:
            logger.warning(f"2GIS geocode client error {response.status_code}: {response.text}")
            return GeocodeResponse(items=[], total=0)

        data = response.json()
        result = data.get("result", {})
        raw_items = result.get("items", [])

        items: list[GeocodeItem] = []
        for raw in raw_items:
            point_data = raw.get("point")
            if not point_data or "lat" not in point_data or "lon" not in point_data:
                centroid = raw.get("geometry", {}).get("centroid")
                if isinstance(centroid, dict) and "lat" in centroid and "lon" in centroid:
                    point_data = centroid

            if not point_data or "lat" not in point_data or "lon" not in point_data:
                continue

            point = Point(lat=float(point_data["lat"]), lon=float(point_data["lon"]))
            name = raw.get("name") or raw.get("address_name") or "Неизвестный адрес"
            full_name = raw.get("full_name") or raw.get("address_name")
            address = raw.get("address_name") or raw.get("full_name")

            items.append(
                GeocodeItem(
                    id=str(raw["id"]) if raw.get("id") is not None else None,
                    name=name,
                    full_name=full_name,
                    address=address,
                    type=raw.get("type"),
                    point=point,
                )
            )

        return GeocodeResponse(items=items, total=len(items))

    async def reverse_geocode(
        self,
        lat: float,
        lon: float,
        limit: int = 5,
    ) -> GeocodeResponse:
        """
        Обратное геокодирование: поиск адреса по географическим координатам.
        """
        self._ensure_api_key()

        params: dict[str, Any] = {
            "lat": lat,
            "lon": lon,
            "key": self.api_key,
            "fields": "items.point,items.address",
            "page_size": min(max(1, limit), 20),
            "locale": "ru_RU",
        }

        url = f"{self.base_url}/3.0/items/geocode"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            logger.error(f"2GIS reverse geocode timeout for {lat},{lon}: {exc}")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="2GIS service timeout during reverse geocode request",
            ) from exc
        except httpx.RequestError as exc:
            logger.error(f"2GIS reverse geocode network error for {lat},{lon}: {exc}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Network error communicating with 2GIS API",
            ) from exc

        if response.status_code == status.HTTP_404_NOT_FOUND:
            return GeocodeResponse(items=[], total=0)

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            logger.error(f"2GIS auth failed: status {response.status_code}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API authorization failure",
            )

        if response.is_server_error:
            logger.error(f"2GIS server error: status {response.status_code}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream 2GIS API server error",
            )

        data = response.json()
        result = data.get("result", {})
        raw_items = result.get("items", [])

        items: list[GeocodeItem] = []
        for raw in raw_items:
            point_data = raw.get("point") or {"lat": lat, "lon": lon}
            point = Point(lat=float(point_data["lat"]), lon=float(point_data["lon"]))
            name = raw.get("name") or raw.get("address_name") or f"{lat:.6f}, {lon:.6f}"
            full_name = raw.get("full_name") or raw.get("address_name")
            address = raw.get("address_name") or raw.get("full_name")

            items.append(
                GeocodeItem(
                    id=str(raw["id"]) if raw.get("id") is not None else None,
                    name=name,
                    full_name=full_name,
                    address=address,
                    type=raw.get("type"),
                    point=point,
                )
            )

        return GeocodeResponse(items=items, total=len(items))


dgis_adapter = DgisAdapter()
