import uvicorn
from fastapi import FastAPI, HTTPException

from parkly.api.health import router as health_router
from parkly.api.router import api_router
from parkly.core.exceptions import AppError
from parkly.core.http.exceptions import base_error_handler, create_error_handler
from parkly.core.http.schemas import ErrorResponse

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

app.include_router(health_router)
app.include_router(api_router)

if __name__ == "__main__":
    uvicorn.run(app, host="localhost", port=8000)
