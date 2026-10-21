import uvicorn
from fastapi import FastAPI

from parkly.api.v1.api import api_router as v1_router

app = FastAPI(
    title="Parkly API",
    description="Сервис умного поиска парковок в Москве (Parkly Backend)",
    version="0.1.0",
)

# Основной префикс API v1
app.include_router(v1_router, prefix="/api/v1")
# Корневой маршрутизатор для обратной совместимости (healthcheck, прямые вызовы)
app.include_router(v1_router)

if __name__ == "__main__":
    uvicorn.run(app, host="localhost", port=8000)
