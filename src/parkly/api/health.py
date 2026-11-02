from fastapi import APIRouter

from parkly.core.logger import logger

router = APIRouter(prefix="", tags=["health"])


@router.get("/health")
async def healthcheck():
    logger.info("health check")
    return {"status": "ok"}
