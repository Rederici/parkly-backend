import uvicorn
from fastapi import FastAPI, HTTPException

from parkly.api.v1.app import router as api_router
from parkly.shared.exceptions import AppError
from parkly.shared.http.exceptions import base_error_handler, create_error_handler
from parkly.shared.http.schemas import ErrorResponse

app = FastAPI(
    exception_handlers={
        AppError: create_error_handler({}),
        HTTPException: base_error_handler,
    },
    responses={
        500: {"model": ErrorResponse, "description": "Internal Server Error"},
    },
)

app.include_router(api_router)

if __name__ == "__main__":
    uvicorn.run(app, host="localhost", port=8000)
