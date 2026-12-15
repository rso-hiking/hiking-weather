"""HTTP endpoint for forecasts. Thin layer: parse the request, call the use case, shape the response."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.domain.entities import GeoPoint
from app.usecases.get_forecast import GetForecast
from app.web.schemas import FORECAST_EXAMPLES, ErrorResponse, ForecastOut

router = APIRouter(tags=["forecast"])


# The use case built in main.py (stored on app.state), handed to the route by Depends.
def get_forecast_use_case(request: Request) -> GetForecast:
    return request.app.state.get_forecast


@router.get(
    "/forecast",
    summary="Daily weather forecast for a point",
    responses={
        # Extra documentation for the normal answer: two full examples in /docs.
        200: {"content": {"application/json": {"examples": FORECAST_EXAMPLES}}},
        422: {
            "model": ErrorResponse,
            "description": "Invalid parameters (code VALIDATION_ERROR)",
        },
        503: {
            "model": ErrorResponse,
            "description": (
                "Open-Meteo is down, too slow or sent nonsense (code WEATHER_UNAVAILABLE). "
                "Temporary: try again later."
            ),
        },
    },
)
def get_forecast(
    use_case: Annotated[GetForecast, Depends(get_forecast_use_case)],
    lat: Annotated[
        float,
        Query(ge=-90, le=90, description="Latitude in degrees", examples=[46.3783]),
    ],
    lon: Annotated[
        float,
        Query(ge=-180, le=180, description="Longitude in degrees", examples=[13.8367]),
    ],
    # The Python name is "day" ("date" would hide the type), the URL parameter is "date".
    day: Annotated[
        dt.date,
        Query(
            alias="date",
            description="The day, YYYY-MM-DD (Slovenian time)",
            examples=["2026-12-20"],
        ),
    ],
) -> ForecastOut:
    """The weather of one day at one point: temperatures, precipitation, wind.

    - The answer is for the point rounded to 0.01° (about 1 km), so nearby points share it.
    - Forecasts come from Open-Meteo and are cached for CACHE_TTL_MINUTES; `fetchedAt` says
      when the forecast was really fetched.
    - For days in the past or more than FORECAST_MAX_DAYS ahead the answer is still 200, with
      `"available": false` and `"forecast": null`, so a client simply shows "no forecast yet".
    """
    result = use_case.execute(GeoPoint(lat=lat, lon=lon), day)
    return ForecastOut.from_entity(result)
