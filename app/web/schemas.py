"""Pydantic models for the HTTP API. They define the JSON shape and become the OpenAPI docs."""

# "import datetime as dt": the response has a field called "date", and a field with the same
# name as its type (date: date) confuses Pydantic. dt.date avoids the clash.
import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.domain.entities import DailyForecast, ForecastResult


class CamelModel(BaseModel):
    """Base for our JSON models: Python attributes stay snake_case, JSON uses camelCase
    (temp_max_c -> tempMaxC)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ErrorResponse(CamelModel):
    """Every error the API returns on purpose has this shape."""

    code: str = Field(
        description="Stable machine-readable code", examples=["WEATHER_UNAVAILABLE"]
    )
    message: str = Field(
        description="Human-readable explanation",
        examples=["The weather provider is not reachable right now. Try again later."],
    )


class HealthOut(BaseModel):
    """Answer of the health endpoints."""

    status: Literal["ok", "unavailable"]
    checks: dict[str, Literal["ok", "down"]] | None = Field(
        default=None,
        description="Result per dependency (only /health/ready)",
        examples=[{"database": "ok"}],
    )


class DailyForecastOut(CamelModel):
    """The weather of one day. A value is null when the source has none for that day."""

    weather_code: int | None = Field(
        description=(
            "WMO weather code: 0 clear sky; 1-3 mainly clear to overcast; 45, 48 fog; "
            "51-57 drizzle; 61-67 rain; 71-77 snow; 80-82 rain showers; 85, 86 snow showers; "
            "95-99 thunderstorm"
        ),
        examples=[3],
    )
    temp_min_c: float | None = Field(
        description="Lowest temperature of the day, °C, 2 m above the ground",
        examples=[-4.2],
    )
    temp_max_c: float | None = Field(
        description="Highest temperature of the day, °C, 2 m above the ground",
        examples=[2.3],
    )
    precipitation_mm: float | None = Field(
        description="Rain, showers and snow of the whole day, in mm of water",
        examples=[1.2],
    )
    precipitation_probability_pct: int | None = Field(
        description="Highest chance of precipitation during the day, %",
        examples=[40],
    )
    wind_max_kmh: float | None = Field(
        description="Strongest wind of the day, km/h, 10 m above the ground",
        examples=[22.0],
    )

    @classmethod
    def from_entity(cls, forecast: DailyForecast) -> "DailyForecastOut":
        return cls(
            weather_code=forecast.weather_code,
            temp_min_c=forecast.temp_min_c,
            temp_max_c=forecast.temp_max_c,
            precipitation_mm=forecast.precipitation_mm,
            precipitation_probability_pct=forecast.precipitation_probability_pct,
            wind_max_kmh=forecast.wind_max_kmh,
        )


class ForecastOut(CamelModel):
    """The forecast for one point on one day, or "not available" for that day."""

    lat: float = Field(
        description="Latitude of the forecast point: the requested one, rounded to 0.01° (~1 km)",
        examples=[46.38],
    )
    lon: float = Field(
        description="Longitude of the forecast point, rounded to 0.01°",
        examples=[13.84],
    )
    date: dt.date = Field(
        description="The day (Slovenian time)", examples=["2026-12-20"]
    )
    available: bool = Field(
        description=(
            "false when the day is outside the forecast window (in the past, or more than "
            "FORECAST_MAX_DAYS days ahead). Then forecast and fetchedAt are null."
        ),
        examples=[True],
    )
    forecast: DailyForecastOut | None = Field(
        description="The weather of the day; null when not available"
    )
    source: str = Field(
        description="Where the forecast comes from", examples=["open-meteo"]
    )
    fetched_at: dt.datetime | None = Field(
        description=(
            "When the forecast was fetched from the source (UTC). Older than now when it came "
            "from our cache. null when not available."
        ),
        examples=["2026-12-15T10:02:00Z"],
    )

    @classmethod
    def from_entity(cls, result: ForecastResult) -> "ForecastOut":
        return cls(
            lat=result.point.lat,
            lon=result.point.lon,
            date=result.day,
            available=result.available,
            forecast=(
                DailyForecastOut.from_entity(result.forecast)
                if result.forecast is not None
                else None
            ),
            source=result.source,
            fetched_at=result.fetched_at,
        )


# Two complete example answers for /docs (shown as a drop-down on GET /forecast).
FORECAST_EXAMPLES = {
    "available": {
        "summary": "A day inside the forecast window",
        "value": {
            "lat": 46.38,
            "lon": 13.84,
            "date": "2026-12-20",
            "available": True,
            "forecast": {
                "weatherCode": 73,
                "tempMinC": -4.2,
                "tempMaxC": -1.6,
                "precipitationMm": 6.9,
                "precipitationProbabilityPct": 100,
                "windMaxKmh": 14.4,
            },
            "source": "open-meteo",
            "fetchedAt": "2026-12-15T10:02:00Z",
        },
    },
    "notAvailable": {
        "summary": "A day too far ahead (or in the past)",
        "value": {
            "lat": 46.38,
            "lon": 13.84,
            "date": "2027-02-01",
            "available": False,
            "forecast": None,
            "source": "open-meteo",
            "fetchedAt": None,
        },
    },
}
