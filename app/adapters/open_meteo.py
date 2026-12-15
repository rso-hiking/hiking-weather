"""Open-Meteo adapter: implements the WeatherProvider port with one HTTP call.

API docs: https://open-meteo.com/en/docs (free, no API key for non-commercial use).
An answer looks like this (one value per requested day; a value can be null):

    {"daily": {"time": ["2026-12-17"], "weather_code": [85], "temperature_2m_max": [-1.0], ...},
     "daily_units": {"temperature_2m_max": "°C", ...}, ...}

On a bad request Open-Meteo answers 400 with {"error": true, "reason": "..."}.
"""

import logging
from datetime import date

import httpx

from app.domain.entities import LOCAL_TIMEZONE, DailyForecast, GeoPoint
from app.domain.errors import WeatherUnavailable
from app.domain.ports import WeatherProvider

logger = logging.getLogger(__name__)

# Open-Meteo's name of each daily value -> our DailyForecast field. Default units: °C, mm, %, km/h.
DAILY_VARIABLES = {
    "weather_code": "weather_code",
    "temperature_2m_min": "temp_min_c",
    "temperature_2m_max": "temp_max_c",
    "precipitation_sum": "precipitation_mm",
    "precipitation_probability_max": "precipitation_probability_pct",
    "wind_speed_10m_max": "wind_max_kmh",
}
# Fields that are whole numbers; all others are decimals.
INTEGER_FIELDS = {"weather_code", "precipitation_probability_pct"}


def _number(field: str, value: object) -> int | float | None:
    """Open-Meteo's value as our type. Raises TypeError/ValueError if it isn't a number."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field} is not a number: {value!r}")
    return int(value) if field in INTEGER_FIELDS else float(value)


class OpenMeteoClient(WeatherProvider):
    source = "open-meteo"

    def __init__(self, url: str, http: httpx.Client) -> None:
        """url: the forecast endpoint (setting OPEN_METEO_URL).
        http: an httpx client, created in main.py with the timeout from the settings. One client
        per process: it keeps connections open and reuses them, like a database pool."""
        self._url = url
        self._http = http

    def daily_forecast(self, point: GeoPoint, day: date) -> DailyForecast:
        params = {
            "latitude": point.lat,
            "longitude": point.lon,
            "daily": ",".join(DAILY_VARIABLES),
            # Daily values for a day in Slovenian time (required by Open-Meteo for daily values).
            "timezone": LOCAL_TIMEZONE.key,
            # Only the one day we need.
            "start_date": day.isoformat(),
            "end_date": day.isoformat(),
        }
        try:
            response = self._http.get(self._url, params=params)
            # 4xx/5xx -> httpx.HTTPStatusError (a kind of httpx.HTTPError).
            response.raise_for_status()
            daily = response.json()["daily"]
            values = {
                field: _number(field, daily[name][0])
                for name, field in DAILY_VARIABLES.items()
            }
        except httpx.HTTPError as exc:
            # Timeout, no connection, or an error status. The details go to our log only.
            logger.warning("Open-Meteo request failed: %r", exc)
            raise WeatherUnavailable(
                "The weather provider is not reachable right now. Try again later."
            ) from exc
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            # Answered, but not with the JSON we expect (ValueError also covers invalid JSON).
            logger.warning("Open-Meteo sent an unexpected answer: %r", exc)
            raise WeatherUnavailable(
                "The weather provider sent an answer we could not read."
            ) from exc
        return DailyForecast(**values)
