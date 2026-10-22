from fastapi import APIRouter, Query

from parkly.schemas.parking import Parking, ParkingSearchResponse

router = APIRouter(prefix="/parking", tags=["Parking"])


@router.get(
    "/search",
    response_model=ParkingSearchResponse,
    summary="Поиск парковок рядом с точкой",
)
async def search_parking(
        lat: float = Query(..., ge=-90, le=90),
        lon: float = Query(..., ge=-180, le=180),
        radius_m: int = Query(default=3000, ge=1, le=50_000),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=50),
) -> ParkingSearchResponse:
    """Контракт поиска парковок в заданном радиусе."""
    ...


@router.get(
    "/{parking_id}",
    response_model=Parking,
    summary="Получение парковки по ID",
)
async def get_parking(
        parking_id: str,
) -> Parking:
    """Контракт получения парковки по идентификатору."""
    ...
