"""Ports: interfaces the use cases need. Adapters (in app/adapters) implement them."""

from abc import ABC, abstractmethod
from datetime import date

from app.domain.entities import CachedForecast, DailyForecast, GeoPoint


class WeatherProvider(ABC):
    """Where forecasts come from. Today: Open-Meteo over HTTP (adapters/open_meteo.py).

    Because the use case only knows this port, Phase 4 can wrap the provider with retry and a
    circuit breaker without changing the use case.
    """

    # Short name of the source, stored and returned with every forecast, e.g. "open-meteo".
    source: str

    @abstractmethod
    def daily_forecast(self, point: GeoPoint, day: date) -> DailyForecast:
        """The forecast for one day (Slovenian time) at one point.

        Raises WeatherUnavailable if the provider can't answer.
        """


class ForecastCache(ABC):
    """Forecasts we already fetched, so we don't ask the provider again for every request.
    The use cases don't know (or care) if it's memory or PostgreSQL."""

    @abstractmethod
    def get(self, point: GeoPoint, day: date) -> CachedForecast | None:
        """The stored forecast for this point and day (fresh or not), or None."""

    @abstractmethod
    def save(self, entry: CachedForecast) -> None:
        """Store a forecast. Replaces the older one for the same point and day, if any."""

    @abstractmethod
    def is_available(self) -> bool:
        """Can the cache be used right now? Used by the readiness probe (R11)."""
