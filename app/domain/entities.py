"""Core business objects of the weather service. Pure Python: no FastAPI, Pydantic, SQL or HTTP."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

# Our users hike in Slovenia, so "a day" always means a day in Slovenian time. The same time
# zone is sent to Open-Meteo, so its daily values (max temperature, rain sum, ...) are for
# exactly that day.
LOCAL_TIMEZONE = ZoneInfo("Europe/Ljubljana")

# Points are rounded to 2 decimals: 0.01° is about 1.1 km north-south and 0.8 km east-west in
# Slovenia. The weather doesn't change within a kilometre, and requests for nearby points (e.g.
# two trails starting from the same parking lot) then share one cache entry.
COORDINATE_DECIMALS = 2


@dataclass(frozen=True)
class GeoPoint:
    """A point on Earth in WGS 84 degrees (the coordinate system of GPS)."""

    lat: float
    lon: float

    def rounded(self) -> "GeoPoint":
        """The point the forecast is for: this one, rounded to 0.01°."""
        return GeoPoint(
            lat=round(self.lat, COORDINATE_DECIMALS),
            lon=round(self.lon, COORDINATE_DECIMALS),
        )


@dataclass(frozen=True)
class DailyForecast:
    """The weather of one day at one point.

    A value is None when the provider has none (e.g. Open-Meteo gives no rain probability for
    its last forecast day).
    """

    # WMO weather code: 0 = clear sky, 3 = overcast, 61 = rain, 71 = snow, 95 = thunderstorm, ...
    weather_code: int | None
    temp_min_c: float | None
    temp_max_c: float | None
    precipitation_mm: float | None  # rain + showers + snow, as water
    precipitation_probability_pct: int | None  # highest chance of rain during the day
    wind_max_kmh: float | None  # strongest wind 10 m above the ground


@dataclass(frozen=True)
class ForecastWindow:
    """The days we give a forecast for: from today (in Slovenia) to today + max_days.

    Past days are outside too: this service forecasts, it doesn't keep weather history.
    """

    max_days: int

    def contains(self, day: date, now: datetime) -> bool:
        # "Today" in Slovenia, not in UTC: at 00:30 on 16 Dec in Ljubljana it's still the 15th
        # in UTC, but a hiker means the 16th.
        today = now.astimezone(LOCAL_TIMEZONE).date()
        return today <= day <= today + timedelta(days=self.max_days)


@dataclass(frozen=True)
class ForecastResult:
    """The answer of GetForecast. forecast and fetched_at are None when there is no forecast
    for this day (outside the forecast window)."""

    point: GeoPoint
    day: date
    source: str  # where the forecast comes from, e.g. "open-meteo"
    forecast: DailyForecast | None = None
    fetched_at: datetime | None = None  # when it was fetched from the source (UTC)

    @property
    def available(self) -> bool:
        return self.forecast is not None


@dataclass(frozen=True)
class CachedForecast:
    """A forecast as kept in the cache: for which point and day, from where, and when."""

    point: GeoPoint
    day: date
    forecast: DailyForecast
    source: str
    fetched_at: datetime

    def is_fresh(self, now: datetime, ttl: timedelta) -> bool:
        """Young enough to use? Forecasts change during the day, so old entries are re-fetched."""
        return now - self.fetched_at < ttl

    def to_result(self) -> ForecastResult:
        return ForecastResult(
            point=self.point,
            day=self.day,
            source=self.source,
            forecast=self.forecast,
            fetched_at=self.fetched_at,
        )
