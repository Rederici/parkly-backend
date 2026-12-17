from fastapi import APIRouter, HTTPException, Query

from parkly.dgis.dependencies import ParkingRepositoryDep
from parkly.parking.dependencies import ParkingSearchServiceDep
from parkly.parking.schemas import Parking, ParkingSearchResponse

router = APIRouter(prefix="/parking", tags=["parking"])


@router.get(
    "/search",
    response_model=ParkingSearchResponse,
    summary="Поиск парковок рядом с точкой",
)
async def search_parking(
    search_service: ParkingSearchServiceDep,
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_m: int = Query(default=3000, ge=1, le=50_000),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
) -> ParkingSearchResponse:
    """Поиск парковок в заданном радиусе по данным 2ГИС."""
    return await search_service.search(lat, lon, radius_m, page, page_size)


@router.get(
    "/{parking_id}",
    response_model=Parking,
    summary="Получение парковки по ID",
)
async def get_parking(
    parking_id: str,
    repository: ParkingRepositoryDep,
) -> Parking:
    """Получение парковки 2ГИС по идентификатору."""
    parking = await repository.by_id(parking_id)
    if parking is None:
        raise HTTPException(status_code=404, detail="Парковка не найдена")
    return parking
