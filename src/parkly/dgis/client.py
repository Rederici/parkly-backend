from typing import Self

import httpx
from fastapi import HTTPException

BASE_URL = "https://catalog.api.2gis.com/3.0"


class TwoGisClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = BASE_URL,
        locale: str = "ru_RU",
        timeout: float = 10.0,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("api_key для 2GIS не задан")
        self._api_key = api_key
        self._locale = locale
        self._max_retries = max_retries
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get(self, path: str, params: dict) -> dict:
        """Запрос к 2ГИС без передачи ключа в ответ приложения."""
        try:
            response = await self._client.get(
                path, params={**params, "key": self._api_key, "locale": self._locale}
            )
            if response.status_code == 404:
                return {"result": {"items": [], "total": 0}}
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(status_code=502, detail="Ошибка запроса к 2ГИС") from None
        if not isinstance(data, dict):
            raise HTTPException(status_code=502, detail="Некорректный ответ 2ГИС")
        code = data.get("meta", {}).get("code")
        if code == 404:
            return {"result": {"items": [], "total": 0}}
        if code != 200 or not isinstance(data.get("result"), dict):
            raise HTTPException(status_code=502, detail="2ГИС не обработал запрос")
        return data
