"""Tests for the Open-Meteo adapter, without the network.

httpx.MockTransport replaces the network: every request goes to our `handler` function, which
answers like Open-Meteo would (or fails like the network would).
"""

from datetime import date

import httpx
import pytest

from app.adapters.open_meteo import OpenMeteoClient
from app.domain.entities import DailyForecast, GeoPoint
from app.domain.errors import WeatherUnavailable

URL = "https://api.open-meteo.com/v1/forecast"
POINT = GeoPoint(lat=46.38, lon=13.84)
DAY = date(2026, 12, 17)

# A real answer of Open-Meteo for this point and day (shortened), 15 Dec 2026.
REAL_ANSWER = {
    "latitude": 46.37437,
    "longitude": 13.847472,
    "timezone": "Europe/Ljubljana",
    "daily_units": {"temperature_2m_max": "°C"},
    "daily": {
        "time": ["2026-12-17"],
        "weather_code": [85],
        "temperature_2m_max": [-1.0],
        "temperature_2m_min": [-3.7],
        "precipitation_sum": [0.90],
        "precipitation_probability_max": [50],
        "wind_speed_10m_max": [34.0],
    },
}


def client_answering(handler) -> OpenMeteoClient:
    return OpenMeteoClient(URL, httpx.Client(transport=httpx.MockTransport(handler)))


def test_asks_for_one_day_in_slovenian_time_and_reads_the_answer():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=REAL_ANSWER)

    forecast = client_answering(handler).daily_forecast(POINT, DAY)

    assert forecast == DailyForecast(
        weather_code=85,
        temp_min_c=-3.7,
        temp_max_c=-1.0,
        precipitation_mm=0.9,
        precipitation_probability_pct=50,
        wind_max_kmh=34.0,
    )
    params = requests[0].url.params
    assert params["latitude"] == "46.38"
    assert params["longitude"] == "13.84"
    assert params["timezone"] == "Europe/Ljubljana"
    assert params["start_date"] == params["end_date"] == "2026-12-17"
    assert "precipitation_probability_max" in params["daily"].split(",")


def test_missing_values_become_none():
    answer = {
        "daily": {**REAL_ANSWER["daily"], "precipitation_probability_max": [None]}
    }

    forecast = client_answering(
        lambda request: httpx.Response(200, json=answer)
    ).daily_forecast(POINT, DAY)

    assert forecast.precipitation_probability_pct is None
    assert forecast.temp_max_c == -1.0


def test_error_status_means_unavailable():
    error = {"error": True, "reason": "Parameter 'start_date' is out of allowed range"}

    with pytest.raises(WeatherUnavailable):
        client_answering(
            lambda request: httpx.Response(400, json=error)
        ).daily_forecast(POINT, DAY)


def test_timeout_means_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Open-Meteo is too slow", request=request)

    with pytest.raises(WeatherUnavailable):
        client_answering(handler).daily_forecast(POINT, DAY)


@pytest.mark.parametrize(
    "body",
    [
        b"<html>Bad gateway</html>",  # not JSON at all
        b'{"hourly": {}}',  # JSON, but no daily values
        b'{"daily": {"time": []}}',  # daily values missing
        b'{"daily": {"time": ["2026-12-17"], "weather_code": ["sunny"]}}',  # not a number
    ],
)
def test_unexpected_answer_means_unavailable(body):
    with pytest.raises(WeatherUnavailable):
        client_answering(
            lambda request: httpx.Response(200, content=body)
        ).daily_forecast(POINT, DAY)
