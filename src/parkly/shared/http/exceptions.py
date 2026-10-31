from collections.abc import Mapping

from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from parkly.shared.exceptions import AppError

from .schemas import ErrorResponse

type ExceptionMapper = Mapping[type[AppError], int]


def get_status_code(exc: AppError, mapping: ExceptionMapper) -> int:
    for error_type in type(exc).__mro__:
        if status_code := mapping.get(error_type):
            return status_code

    return 500


async def base_error_handler(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(message=exc.detail).model_dump(mode="json"),
    )


def create_error_handler(mapping: ExceptionMapper):
    async def error_handler(_: Request, exc: AppError) -> JSONResponse:
        status_code = get_status_code(exc, mapping)
        message = exc.message or "Internal Server Error"

        return JSONResponse(
            status_code=status_code,
            content=ErrorResponse(message=message).model_dump(mode="json"),
        )

    return error_handler
