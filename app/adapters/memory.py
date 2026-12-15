"""In-memory implementation of the ForecastCache port.

Used when DATABASE_URL is not set (quick local runs) and in unit tests. The entries are lost
when the process stops. PostgresForecastCache (adapters/db/cache.py) implements the same port.
"""

from datetime import date

from app.domain.entities import CachedForecast, GeoPoint
from app.domain.ports import ForecastCache


class InMemoryForecastCache(ForecastCache):
    def __init__(self) -> None:
        # (point, day) -> entry. GeoPoint is a frozen dataclass, so it can be a dict key.
        self._entries: dict[tuple[GeoPoint, date], CachedForecast] = {}

    def get(self, point: GeoPoint, day: date) -> CachedForecast | None:
        return self._entries.get((point, day))

    def save(self, entry: CachedForecast) -> None:
        self._entries[(entry.point, entry.day)] = entry

    def is_available(self) -> bool:
        return True
