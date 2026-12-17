from fastapi import APIRouter

from parkly.geo.router import router as geo_router
from parkly.parking.router import router as parking_router
from parkly.recommendation.router import router as recommendation_router

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(geo_router)
v1_router.include_router(parking_router)
v1_router.include_router(recommendation_router)
