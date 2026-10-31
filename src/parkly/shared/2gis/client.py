BASE_URL = BASE_URL = "https://catalog.api.2gis.com/3.0"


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
        self._client = client or httpx.AsyncClient(
            base_url=base_url, timeout=timeout
        )

        async def __aenter__(self) -> TwoGisClient:
            return self

        async def __aexit__(self, *exc_info: object) -> None:
            await self.aclose()

        async def aclose(self) -> None:
            if self._owns_client:
                await self._client.aclose()
