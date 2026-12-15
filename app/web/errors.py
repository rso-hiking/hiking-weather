"""Turn errors into HTTP responses that all have one JSON shape: ErrorResponse {code, message}.

So a client (the UI, the plans service) handles every error the same way: show `message`,
decide by `code`.

| code                | status | when                                                       |
|---------------------|--------|------------------------------------------------------------|
| VALIDATION_ERROR    | 422    | wrong/missing parameters (checked before our code)         |
| WEATHER_UNAVAILABLE | 503    | Open-Meteo is down, too slow or answered nonsense          |
"""

from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.errors import DomainError, WeatherUnavailable
from app.web.schemas import ErrorResponse

# Business error class -> HTTP status. Anything not listed is a 400.
# 503 = "Service Unavailable": a temporary problem, the client may try again later.
STATUS_BY_ERROR: dict[type[DomainError], int] = {
    WeatherUnavailable: 503,
}


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(code=code, message=message).model_dump(),
    )


def describe(errors: Sequence[Any]) -> str:
    """FastAPI's list of validation errors as one readable line, e.g.
    "query.lat: Input should be less than or equal to 90"."""
    return "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in errors
    )


def register_error_handlers(app: FastAPI) -> None:
    """When a route or use case raises one of these errors, FastAPI calls the matching
    handler instead of answering 500. So use cases just raise WeatherUnavailable, and they
    never need to know about HTTP status codes."""

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return error_response(STATUS_BY_ERROR.get(type(exc), 400), exc.code, str(exc))

    # FastAPI's own checks (types, ranges, required fields). By default it answers
    # {"detail": [...]}; we answer in our ErrorResponse shape instead.
    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "VALIDATION_ERROR", describe(exc.errors()))
