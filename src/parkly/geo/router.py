from fastapi import APIRouter, HTTPException, Query, status

from parkly.core.logger import logger
from parkly.dgis.dependencies import DgisAdapterDep
from parkly.geo import local
from parkly.geo.schemas import GeocodeResponse, SuggestResponse

router = APIRouter(prefix="", tags=["geo"])


@router.get(
    "/suggest",
    response_model=SuggestResponse,
    summary="Автодополнение адресов (Suggest / Autocomplete)",
    description=(
        "Проксирует запрос к 2GIS Geosuggest, ограничивает поиск Москвой (region_id=32), "
        "нормализует ответ и возвращает подсказки адресов с координатами (когда они доступны)."
    ),
)
async def suggest(
    dgis_adapter: DgisAdapterDep,
    q: str = Query(
        ...,
        description="Текст запроса, вводимый пользователем в поисковую строку",
        examples=["Тверская", "Красная площадь 1", "Ленинский"],
    ),
    region_id: int | None = Query(
        default=None,
        description="ID региона 2GIS (по умолчанию 32 - Москва)",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Лимит возвращаемых подсказок",
    ),
) -> SuggestResponse:
    logger.info(f"API suggest request: q='{q}', region_id={region_id}, limit={limit}")
    if not local.is_real_key(dgis_adapter._api_key):
        return local.suggest(q, limit)
    return await dgis_adapter.suggest(
        query=q,
        region_id=region_id,
        limit=limit,
    )


@router.get(
    "/geocode",
    response_model=GeocodeResponse,
    summary="Геокодирование (прямое и обратное)",
    description=(
        "Прямое геокодирование при передаче параметра 'q' (поиск координат по адресу в Москве) "
        "или обратное геокодирование при передаче 'lat' и 'lon' (поиск адреса по координатам)."
    ),
)
async def geocode(
    dgis_adapter: DgisAdapterDep,
    q: str | None = Query(
        default=None,
        description="Адрес для прямого геокодирования (преобразование в координаты)",
        examples=["Москва, ул. Тверская 1"],
    ),
    lat: float | None = Query(
        default=None,
        description="Широта для обратного геокодирования",
        examples=[55.7558],
    ),
    lon: float | None = Query(
        default=None,
        description="Долгота для обратного геокодирования",
        examples=[37.6173],
    ),
    region_id: int | None = Query(
        default=None,
        description="ID региона 2GIS (по умолчанию 32 - Москва)",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Максимальное число результатов",
    ),
) -> GeocodeResponse:
    if q and q.strip():
        logger.info(f"API geocode direct request: q='{q}', region_id={region_id}")
        if not local.is_real_key(dgis_adapter._api_key):
            return local.geocode(q, limit)
        return await dgis_adapter.geocode(
            query=q,
            region_id=region_id,
            limit=limit,
        )

    if lat is not None and lon is not None:
        logger.info(f"API geocode reverse request: lat={lat}, lon={lon}")
        return await dgis_adapter.reverse_geocode(
            lat=lat,
            lon=lon,
            limit=limit,
        )

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Укажите параметр 'q' для прямого геокодирования или пару 'lat' и 'lon' для обратного геокодирования.",
    )


@router.get(
    "/geocode/reverse",
    response_model=GeocodeResponse,
    summary="Обратное геокодирование (по координатам)",
    description="Определение адреса и объекта по географическим координатам (широта и долгота).",
)
async def reverse_geocode(
    dgis_adapter: DgisAdapterDep,
    lat: float = Query(..., description="Широта точки"),
    lon: float = Query(..., description="Долгота точки"),
    limit: int = Query(default=5, ge=1, le=20, description="Максимальное число результатов"),
) -> GeocodeResponse:
    logger.info(f"API reverse_geocode explicit request: lat={lat}, lon={lon}")
    return await dgis_adapter.reverse_geocode(
        lat=lat,
        lon=lon,
        limit=limit,
    )
