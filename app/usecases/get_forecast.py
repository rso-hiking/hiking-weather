"""Use case: the weather forecast for one point on one day, with a cache in front of the provider."""

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from app.domain.entities import (
    CachedForecast,
    ForecastResult,
    ForecastWindow,
    GeoPoint,
)
from app.domain.ports import ForecastCache, WeatherProvider

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


class GetForecast:
    """Steps: round the point → check the day is in the window → use the cache if it has a
    fresh entry → otherwise ask the provider and save its answer in the cache.

    Knows nothing about HTTP, Open-Meteo or SQL: it gets the provider and the cache from outside
    (main.py), so tests can give it fakes. `clock` is also injectable, so tests can control "now".
    """

    def __init__(
        self,
        provider: WeatherProvider,
        cache: ForecastCache,
        window: ForecastWindow,
        cache_ttl: timedelta,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._provider = provider
        self._cache = cache
        self._window = window
        self._cache_ttl = cache_ttl
        self._clock = clock

    def execute(self, point: GeoPoint, day: date) -> ForecastResult:
        """Raises WeatherUnavailable if the provider is needed but can't answer."""
        point = point.rounded()
        now = self._clock()

        # Too far ahead (or in the past) is not an error: the caller shows "no forecast yet".
        if not self._window.contains(day, now):
            return ForecastResult(point=point, day=day, source=self._provider.source)

        cached = self._cache.get(point, day)
        if cached is not None and cached.is_fresh(now, self._cache_ttl):
            logger.debug("Cache hit: %s on %s", point, day)
            return cached.to_result()

        forecast = self._provider.daily_forecast(point, day)
        entry = CachedForecast(
            point=point,
            day=day,
            forecast=forecast,
            source=self._provider.source,
            fetched_at=now,
        )
        self._cache.save(entry)
        logger.info("Fetched from %s: %s on %s", entry.source, point, day)
        return entry.to_result()
