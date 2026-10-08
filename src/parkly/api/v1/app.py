from fastapi import APIRouter

from parkly.utils.logger import logger

router = APIRouter(prefix="/src")


@router.post("/health-check")
async def healthcheck():
    logger.info("health check")
    return {"status": "ok"}
