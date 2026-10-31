from fastapi import APIRouter

from parkly.utils.logger import logger

router = APIRouter(prefix="", tags=["app"])


@router.get("/health")
async def healthcheck():
    logger.info("health check")
    return {"status": "ok"}
