"""Error response format and the exception handlers registered in main.py."""

import logging

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    """Single error detail."""

    kind: str | None = None
    message: str


class ErrorResponse(BaseModel):
    """Body of every error response."""

    code: str
    message: str
    details: list[ErrorDetail] | None = None


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Return the validation errors, without the submitted values."""
    details = [
        ErrorDetail(
            kind=".".join(str(loc) for loc in err["loc"][1:]) or None,
            message=err["msg"],
        )
        for err in exc.errors()
    ]

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            code="VALIDATION_ERROR",
            message="Request validation failed",
            details=details,
        ).model_dump(),
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle all HTTPExceptions with standard format."""
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        500: "INTERNAL_SERVER_ERROR",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            code=code_map.get(exc.status_code, "HTTP_ERROR"), message=exc.detail
        ).model_dump(),
    )


async def wireguard_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log a failed wg / wg-quick command and return a neutral message.

    The command output (stderr, paths, keys of the configuration) stays in the
    server logs and never reaches the client.
    """
    logger.error(
        "WireGuard command failed on %s %s", request.method, request.url.path, exc_info=exc
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            code="WIREGUARD_ERROR",
            message="WireGuard operation failed. Check the server logs.",
        ).model_dump(),
    )


async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log an unexpected error with its traceback and return a generic message."""
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            code="INTERNAL_SERVER_ERROR", message="Internal server error"
        ).model_dump(),
    )
