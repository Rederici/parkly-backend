from fastapi import APIRouter

from parkly.api.v1.app import router as app_router
from parkly.api.v1.geo import router as geo_router

api_router = APIRouter()

api_router.include_router(app_router)
api_router.include_router(geo_router)
