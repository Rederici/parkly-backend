import uvicorn
from fastapi import FastAPI

from parkly.api.v1.app import router as api_router
from parkly.api.v1.parking import router as parking_router

app = FastAPI()

app.include_router(api_router)

app.include_router(parking_router)

if __name__ == '__main__':
    uvicorn.run(app, host="localhost", port=8000)
