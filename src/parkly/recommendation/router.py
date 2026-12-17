from fastapi import APIRouter, HTTPException

from parkly.core.settings import Settings
from parkly.recommendation.dependencies import RecommendationServiceDep
from parkly.recommendation.schemas import MapArea, RecommendationRequest, RecommendationResponse
from parkly.recommendation.service import OutsideArea
from parkly.routing.exceptions import SnapFailed

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("/area", response_model=MapArea, summary="Где сейчас работает подбор")
async def area() -> MapArea:
    south, west, north, east = Settings.get().recommendation.area
    return MapArea(south=south, west=west, north=north, east=east)


@router.post("", response_model=RecommendationResponse, summary="Подбор парковок для поездки из A в B")
async def recommend(request: RecommendationRequest, service: RecommendationServiceDep) -> RecommendationResponse:
    try:
        return await service.recommend(request)
    except OutsideArea, SnapFailed:
        raise HTTPException(
            status_code=422, detail="Точка вне карты дорог. Сейчас загружен только центр Москвы."
        ) from None
