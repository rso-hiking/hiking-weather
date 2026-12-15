"""Test doubles shared by the unit tests: a fake weather provider and a clock we control."""

from datetime import UTC, date, datetime, timedelta

from app.domain.entities import DailyForecast, GeoPoint
from app.domain.errors import WeatherUnavailable
from app.domain.ports import WeatherProvider

# 10:00 in Ljubljana (UTC+1 in winter), so "today" is 15 Dec 2026 both in UTC and in Slovenia.
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 15)

SUNNY = DailyForecast(
    weather_code=0,
    temp_min_c=-3.5,
    temp_max_c=4.0,
    precipitation_mm=0.0,
    precipitation_probability_pct=5,
    wind_max_kmh=12.0,
)


class FakeProvider(WeatherProvider):
    """Answers SUNNY (or raises, if fail=True) and remembers every call, so tests can check
    whether the provider was asked at all."""

    source = "fake"

    def __init__(self, forecast: DailyForecast = SUNNY, fail: bool = False) -> None:
        self.forecast = forecast
        self.fail = fail
        self.calls: list[tuple[GeoPoint, date]] = []

    def daily_forecast(self, point: GeoPoint, day: date) -> DailyForecast:
        self.calls.append((point, day))
        if self.fail:
            raise WeatherUnavailable("The fake provider is down.")
        return self.forecast


class FakeClock:
    """A clock that only moves when the test says so. Pass the object itself as `clock`."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        """e.g. clock.advance(minutes=30)"""
        self.now += timedelta(**kwargs)
