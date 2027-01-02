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


# Machine-readable code of each HTTP status, relied on by the web app.
_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    413: "CONTENT_TOO_LARGE",
    422: "UNPROCESSABLE_ENTITY",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_SERVER_ERROR",
    502: "BAD_GATEWAY",
}


def _error_response(
    status_code: int, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    """Return an error in the format shared by every handler."""
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            code=_CODES.get(status_code, "HTTP_ERROR"), message=message
        ).model_dump(),
        headers=headers,
    )


class AppError(Exception):
    """Expected application error, raised by services and turned into an HTTP error.

    Services raise these instead of HTTPException, so that they do not depend on
    FastAPI and the CLI or the tests can call them directly.
    """

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, detail: str, *, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.headers = headers


class BadRequestError(AppError):
    """The request is valid but cannot be carried out."""


class UnauthorizedError(AppError):
    """The caller is not authenticated, or its credentials are wrong."""

    status_code = status.HTTP_401_UNAUTHORIZED


class ForbiddenError(AppError):
    """The caller is authenticated but may not do this."""

    status_code = status.HTTP_403_FORBIDDEN


class NotFoundError(AppError):
    """The requested resource does not exist."""

    status_code = status.HTTP_404_NOT_FOUND


class ConflictError(AppError):
    """The resource already exists or is in a conflicting state."""

    status_code = status.HTTP_409_CONFLICT


class UnprocessableError(AppError):
    """The submitted data is refused (kept for the 422 answers of the API)."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT


class TooManyRequestsError(AppError):
    """The caller made too many attempts and must wait."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS


class UpstreamError(AppError):
    """A service the application depends on (identity provider) failed."""

    status_code = status.HTTP_502_BAD_GATEWAY


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Return an expected application error to the client."""
    return _error_response(exc.status_code, exc.detail, exc.headers)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle all HTTPExceptions with standard format."""
    return _error_response(exc.status_code, str(exc.detail), exc.headers)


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
