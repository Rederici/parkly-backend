import uvicorn
from fastapi import FastAPI, HTTPException

from parkly.api.v1.api import api_router as v1_router
from parkly.api.v1.parking import router as parking_router
from parkly.shared.exceptions import AppError
from parkly.shared.http.exceptions import base_error_handler, create_error_handler
from parkly.shared.http.schemas import ErrorResponse

app = FastAPI(
    title="Parkly API",
    description="Сервис умного поиска парковок в Москве (Parkly Backend)",
    version="0.1.0",
    exception_handlers={
        AppError: create_error_handler({}),
        HTTPException: base_error_handler,
    },
    responses={
        500: {"model": ErrorResponse, "description": "Internal Server Error"},
    },
)

# Основной префикс API v1
app.include_router(v1_router, prefix="/api/v1")
# Корневой маршрутизатор для обратной совместимости (healthcheck, прямые вызовы)
app.include_router(v1_router)

app.include_router(parking_router)

if __name__ == '__main__':
    uvicorn.run(app, host="localhost", port=8000)
